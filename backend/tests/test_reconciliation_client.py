"""Unit tests for ReconciliationClient.

Tests cover:
- ReconciliationQuery initialization and to_dict conversion
- ReconciliationClient HTTP operations
- Batch reconciliation with OpenRefine API format
- Entity suggestion with autocomplete
- Entity preview fetching
- Service manifest retrieval
- Client lifecycle (creation and cleanup)
- Error handling for HTTP failures
"""

from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from click.testing import CliRunner
from loguru import logger
from pydantic import SecretStr
from pydantic import ValidationError as PydanticValidationError

from backend.app.clients import reconciliation_client as reconciliation_client_module
from backend.app.clients.reconciliation_client import (
    CandidateVerificationProtocolError,
    CandidateVerificationUnavailableError,
    ReconciliationClient,
    ReconciliationQuery,
    RecordSelectionInvalidRequestError,
    RecordSelectionNotFoundError,
    RecordSelectionProtocolError,
    RecordSelectionTooLargeError,
    RecordSelectionUnavailableError,
    RecordSelectionUnsupportedError,
)
from backend.app.core.config import Settings
from backend.app.models.reconciliation import (
    CandidateVerificationRequestItem,
    ReconciliationCandidate,
)
from scripts.project import auto_reconcile

# pylint: disable=redefined-outer-name

RECONCILIATION_SERVICE_URL = "http://mute:8000"


class TestReconciliationQuery:
    """Tests for ReconciliationQuery class."""

    def test_basic_query_initialization(self):
        """Test creating a basic reconciliation query."""
        query = ReconciliationQuery(query="Test Site", entity_type="Site", limit=5)

        assert query.query == "Test Site"
        assert query.type == "Site"
        assert query.limit == 5
        assert query.properties == []

    def test_query_with_properties(self):
        """Test query with property filters."""
        props = [{"pid": "latitude", "v": 60.0}, {"pid": "longitude", "v": 15.0}]
        query = ReconciliationQuery(query="Site Name", entity_type="Site", properties=props)

        assert query.properties == props

    def test_to_dict_basic(self):
        """Test converting basic query to dict format."""
        query = ReconciliationQuery(query="Test", entity_type="Site", limit=10)
        result = query.to_dict()

        assert result == {"query": "Test", "type": "Site", "limit": 10}

    def test_to_dict_with_properties(self):
        """Test converting query with properties to dict."""
        props = [{"pid": "location", "v": "Sweden"}]
        query = ReconciliationQuery(query="Site", entity_type="Site", limit=5, properties=props)
        result = query.to_dict()

        assert result["properties"] == props
        assert "query" in result
        assert "type" in result
        assert "limit" in result

    def test_to_dict_no_properties(self):
        """Test that empty properties list is included in dict."""
        query = ReconciliationQuery(query="Test", entity_type="Site", limit=10, properties=[])
        result = query.to_dict()

        # Empty list should not be included
        assert "properties" not in result

    def test_default_limit(self):
        """Test default limit value."""
        query = ReconciliationQuery(query="Test", entity_type="Site")
        assert query.limit == 10


class TestReconciliationClient:
    """Tests for ReconciliationClient class."""

    def test_client_initialization(self):
        """Test client initialization with base URL."""
        client = ReconciliationClient(base_url=f"{RECONCILIATION_SERVICE_URL}/reconcile")

        assert client.base_url == f"{RECONCILIATION_SERVICE_URL}/reconcile"
        assert client.timeout == 30.0
        assert client._client is None

    def test_client_initialization_strips_trailing_slash(self):
        """Test that trailing slash is stripped from base URL."""
        client = ReconciliationClient(base_url=f"{RECONCILIATION_SERVICE_URL}/reconcile/")

        assert client.base_url == f"{RECONCILIATION_SERVICE_URL}/reconcile"

    def test_client_custom_timeout(self):
        """Test client with custom timeout."""
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL, timeout=60.0)

        assert client.timeout == 60.0

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("token", "expected"), [("t0ken", "Bearer t0ken"), (None, None), ("", None)])
    async def test_token_is_sent_with_get_and_post(self, token: str | None, expected: str | None):
        """Every request carries the token; without one no Authorization header is sent."""
        requests: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return httpx.Response(200, json={"q0": {"result": []}})

        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL, api_token=token)
        http_client = await client._get_client()
        http_client._transport = httpx.MockTransport(handler)
        http_client._mounts = {}
        await client.check_health()
        await client.reconcile_batch({"q0": ReconciliationQuery(query="Test", entity_type="site")})
        await client.close()

        assert [request.method for request in requests] == ["GET", "POST"]
        assert [request.headers.get("Authorization") for request in requests] == [expected, expected]

    @pytest.mark.asyncio
    async def test_token_is_not_sent_to_a_redirect_target(self):
        """A redirect is not followed, so the token stays with the configured service."""
        requests: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return httpx.Response(302, headers={"Location": "http://elsewhere.test/reconcile"})

        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL, api_token="t0ken")
        http_client = await client._get_client()
        http_client._transport = httpx.MockTransport(handler)
        http_client._mounts = {}
        await client.check_health()
        await client.close()

        assert [request.url.host for request in requests] == ["mute"]

    @pytest.mark.asyncio
    async def test_environment_proxy_is_ignored(self, monkeypatch: pytest.MonkeyPatch):
        """Requests go straight to the service, so a proxy never receives the token."""
        monkeypatch.setenv("HTTP_PROXY", "http://proxy.test:3128")
        monkeypatch.delenv("NO_PROXY", raising=False)
        monkeypatch.delenv("no_proxy", raising=False)
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL, api_token="t0ken")
        http_client = await client._get_client()

        assert http_client._transport_for_url(httpx.URL(RECONCILIATION_SERVICE_URL)) is http_client._transport
        await client.close()

    def test_auto_reconcile_help_explains_when_the_token_is_sent(self):
        """The help names both settings that must change together."""
        result = CliRunner().invoke(auto_reconcile.main, ["--help"])

        assert result.exit_code == 0
        assert "SHAPE_SHIFTER_RECONCILIATION_SERVICE_URL" in result.output
        assert "SHAPE_SHIFTER_AUTHORITY_SERVICE_TOKEN" in result.output

    @pytest.mark.asyncio
    async def test_token_is_absent_from_logs(self):
        """Client logging never contains the token."""
        messages: list[str] = []
        handler_id = logger.add(lambda message: messages.append(str(message)), level="DEBUG")
        try:
            client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL, api_token="recognizable-t0ken")
            http_client = await client._get_client()
            http_client._transport = httpx.MockTransport(lambda _: httpx.Response(401, json={"detail": "refused"}))
            http_client._mounts = {}
            await client.check_health()
            await client.close()
        finally:
            logger.remove(handler_id)

        assert messages
        assert "recognizable-t0ken" not in "".join(messages)

    @pytest.mark.parametrize(
        ("service_url", "expected"),
        [
            ("http://configured:8000", "t0ken"),
            ("http://configured:8000/", "t0ken"),
            ("http://other:8000", None),
            ("http://configured:8000.other.test", None),
        ],
    )
    def test_auto_reconcile_sends_the_token_only_to_the_configured_service(
        self, monkeypatch: pytest.MonkeyPatch, service_url: str, expected: str | None
    ):
        """--service-url can name any address; only the configured one receives the token."""
        settings = Settings(RECONCILIATION_SERVICE_URL="http://configured:8000", AUTHORITY_SERVICE_TOKEN=SecretStr("t0ken"))
        monkeypatch.setattr(auto_reconcile, "settings", settings)

        assert auto_reconcile.service_token(service_url) == expected

    @pytest.mark.asyncio
    async def test_get_client_creates_client(self):
        """Test that _get_client creates HTTP client."""
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)

        http_client = await client._get_client()

        assert http_client is not None
        assert isinstance(http_client, httpx.AsyncClient)
        assert client._client is http_client

        # Cleanup
        await client.close()


class TestCandidateVerification:
    @staticmethod
    def _items(count: int) -> list[CandidateVerificationRequestItem]:
        return [CandidateVerificationRequestItem(type="site", id=f"https://w3id.org/sead/id/site/{index + 1}") for index in range(count)]

    @staticmethod
    def _response(items: list[dict[str, str]]) -> MagicMock:
        response = MagicMock()
        response.status_code = 200
        response.raise_for_status = MagicMock()
        response.json = MagicMock(
            return_value={
                "results": [
                    {
                        **item,
                        "outcome": "exists",
                        "aggregate_id": int(item["id"].rsplit("/", 1)[-1]),
                    }
                    for item in items
                ]
            }
        )
        return response

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("count", "expected_batch_sizes"), [(1, [1]), (100, [100]), (101, [100, 1])])
    async def test_verification_batches_preserve_order_and_candidate_identity(self, count, expected_batch_sizes):
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)
        items = self._items(count)
        chunks = [items[offset : offset + 100] for offset in range(0, count, 100)]
        mock_http_client = AsyncMock()
        mock_http_client.post.side_effect = [self._response([item.model_dump() for item in chunk]) for chunk in chunks]

        with patch.object(client, "_get_client", return_value=mock_http_client):
            results = await client.verify_candidates(items)

        assert [len(call.kwargs["json"]["items"]) for call in mock_http_client.post.call_args_list] == expected_batch_sizes
        assert [result.id for result in results] == [item.id for item in items]
        assert [result.aggregate_id for result in results] == list(range(1, count + 1))

    @pytest.mark.asyncio
    async def test_empty_verification_does_not_make_a_request(self):
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)
        with patch.object(client, "_get_client", new=AsyncMock()) as get_client:
            assert await client.verify_candidates([]) == []
        get_client.assert_not_awaited()

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "payload",
        [
            {"results": []},
            {
                "results": [
                    {
                        "type": "site",
                        "id": "https://w3id.org/sead/id/site/2",
                        "outcome": "exists",
                        "aggregate_id": 2,
                    }
                ]
            },
            {
                "results": [
                    {
                        "type": "site",
                        "id": "https://w3id.org/sead/id/site/1",
                        "outcome": "unsupported_type",
                    }
                ]
            },
            {
                "results": [
                    {
                        "type": "site",
                        "id": "https://w3id.org/sead/id/site/1",
                        "outcome": "exists",
                    }
                ]
            },
        ],
    )
    async def test_invalid_or_unsupported_verification_responses_raise_protocol_error(self, payload):
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)
        mock_http_client = AsyncMock()
        response = MagicMock()
        response.status_code = 200
        response.raise_for_status = MagicMock()
        response.json = MagicMock(return_value=payload)
        mock_http_client.post.return_value = response

        with patch.object(client, "_get_client", return_value=mock_http_client):
            with pytest.raises(CandidateVerificationProtocolError):
                await client.verify_candidates(self._items(1))

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "failure",
        [
            httpx.ConnectError("connection refused"),
            httpx.TimeoutException("request timed out"),
        ],
    )
    async def test_connection_and_timeout_failures_are_reported_as_unavailable(self, failure):
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)
        mock_http_client = AsyncMock()
        mock_http_client.post.side_effect = failure

        with patch.object(client, "_get_client", return_value=mock_http_client):
            with pytest.raises(CandidateVerificationUnavailableError):
                await client.verify_candidates(self._items(1))

    @pytest.mark.asyncio
    async def test_database_unavailable_status_is_reported_as_unavailable(self):
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)
        mock_http_client = AsyncMock()
        response = MagicMock()
        response.status_code = 503
        mock_http_client.post.return_value = response

        with patch.object(client, "_get_client", return_value=mock_http_client):
            with pytest.raises(CandidateVerificationUnavailableError):
                await client.verify_candidates(self._items(1))

    @pytest.mark.asyncio
    async def test_http_and_json_errors_are_reported_as_protocol_errors(self):
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)
        mock_http_client = AsyncMock()
        response = MagicMock()
        response.status_code = 500
        response.raise_for_status.side_effect = httpx.HTTPStatusError(
            "server error",
            request=httpx.Request("POST", "http://authority/reconcile/verify-candidates"),
            response=httpx.Response(500),
        )
        mock_http_client.post.return_value = response

        with patch.object(client, "_get_client", return_value=mock_http_client):
            with pytest.raises(CandidateVerificationProtocolError):
                await client.verify_candidates(self._items(1))

        response.status_code = 200
        response.raise_for_status.side_effect = None
        response.json.side_effect = ValueError("invalid JSON")
        with patch.object(client, "_get_client", return_value=mock_http_client):
            with pytest.raises(CandidateVerificationProtocolError):
                await client.verify_candidates(self._items(1))


class TestReconciliationClientLifecycle:
    @pytest.mark.asyncio
    async def test_get_client_reuses_existing(self):
        """Test that _get_client reuses existing client."""
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)

        http_client1 = await client._get_client()
        http_client2 = await client._get_client()

        assert http_client1 is http_client2

        # Cleanup
        await client.close()

    @pytest.mark.asyncio
    async def test_close_cleans_up_client(self):
        """Test that close properly cleans up HTTP client."""
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)

        # Create client
        await client._get_client()
        assert client._client is not None

        # Close
        await client.close()
        assert client._client is None

    @pytest.mark.asyncio
    async def test_close_when_no_client(self):
        """Test that close works when no client exists."""
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)

        # Should not raise
        await client.close()
        assert client._client is None


class TestReconciliationClientBatchReconcile:
    """Tests for ReconciliationClient.reconcile_batch method."""

    @pytest.mark.asyncio
    async def test_translated_and_omitted_results(self):
        response = {
            "q0": {
                "result": [{"id": "feature/1", "name": "Hearth", "score": 85, "match": False, "matched_term": "hearth"}],
                "translation": {"source_language": "sv", "target_language": "en", "terms": ["hearth", "fireplace"]},
            },
            "q1": {"result": [], "translation": {"source_language": "sv", "target_language": "en", "terms": ["pit"]}},
            "q2": {"result": []},
        }
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)
        http_client = await client._get_client()
        http_client._transport = httpx.MockTransport(lambda _: httpx.Response(200, json=response))
        queries = {f"q{index}": ReconciliationQuery(query="label", entity_type="feature_type") for index in range(4)}

        try:
            results = await client.reconcile_batch(queries)
        finally:
            await client.close()

        assert results["q0"].candidates[0].matched_term == "hearth"
        assert results["q0"].candidates[0].match is False
        assert results["q0"].translation.terms == ["hearth", "fireplace"]
        assert results["q1"].candidates == [] and results["q1"].translation.terms == ["pit"]
        assert results["q2"].translation is None
        assert "q3" not in results

    @pytest.mark.asyncio
    @pytest.mark.parametrize("translation", [None, {}, {"source_language": "sv", "target_language": "en", "terms": "hearth"}])
    async def test_malformed_present_translation_is_rejected(self, translation):
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)
        http_client = await client._get_client()
        http_client._transport = httpx.MockTransport(lambda _: httpx.Response(200, json={"q0": {"result": [], "translation": translation}}))
        try:
            with pytest.raises(PydanticValidationError):
                await client.reconcile_batch({"q0": ReconciliationQuery(query="label", entity_type="feature_type")})
        finally:
            await client.close()

    @pytest.mark.asyncio
    async def test_reconcile_batch_basic(self):
        """Test basic batch reconciliation."""
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)

        queries = {
            "q0": ReconciliationQuery(query="SITE001", entity_type="Site", limit=3),
            "q1": ReconciliationQuery(query="SITE002", entity_type="Site", limit=3),
        }

        mock_response = {
            "q0": {
                "result": [
                    {"id": "site_1", "name": "Site 001", "score": 95.5, "match": True},
                    {"id": "site_2", "name": "Site 001 Backup", "score": 85.0, "match": False},
                ]
            },
            "q1": {"result": [{"id": "site_3", "name": "Site 002", "score": 98.0, "match": True}]},
        }

        mock_http_client = AsyncMock()
        mock_response_obj = MagicMock()
        mock_response_obj.json = MagicMock(return_value=mock_response)
        mock_response_obj.raise_for_status = MagicMock()
        mock_http_client.post.return_value = mock_response_obj

        with patch.object(client, "_get_client", return_value=mock_http_client):
            result = await client.reconcile_batch(queries)

            assert len(result) == 2
            assert "q0" in result
            assert "q1" in result

            # Check q0 results
            assert len(result["q0"].candidates) == 2
            assert isinstance(result["q0"].candidates[0], ReconciliationCandidate)
            assert result["q0"].candidates[0].id == "site_1"
            assert result["q0"].candidates[0].name == "Site 001"
            assert result["q0"].candidates[0].score == 95.5
            assert result["q0"].candidates[0].match is True
            assert result["q0"].translation is None

            # Check q1 results
            assert len(result["q1"].candidates) == 1
            assert result["q1"].candidates[0].id == "site_3"

        await client.close()

    @pytest.mark.asyncio
    async def test_reconcile_batch_empty_results(self):
        """Test batch reconciliation with no matches."""
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)

        queries = {"q0": ReconciliationQuery(query="UNKNOWN", entity_type="Site")}

        mock_response = {"q0": {"result": []}}

        mock_http_client = AsyncMock()
        mock_response_obj = MagicMock()
        mock_response_obj.json = MagicMock(return_value=mock_response)
        mock_response_obj.raise_for_status = MagicMock()
        mock_http_client.post.return_value = mock_response_obj

        with patch.object(client, "_get_client", return_value=mock_http_client):
            result = await client.reconcile_batch(queries)

            assert len(result) == 1
            assert result["q0"].candidates == []

        await client.close()

    @pytest.mark.asyncio
    async def test_reconcile_batch_http_error(self):
        """Test batch reconciliation handles HTTP errors."""
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)

        queries = {"q0": ReconciliationQuery(query="Test", entity_type="Site")}

        mock_http_client = AsyncMock()
        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock(
            side_effect=httpx.HTTPStatusError("500 Server Error", request=MagicMock(), response=MagicMock())
        )
        mock_http_client.post.return_value = mock_response

        with patch.object(client, "_get_client", return_value=mock_http_client):
            with pytest.raises(httpx.HTTPStatusError):
                await client.reconcile_batch(queries)

        await client.close()

    @pytest.mark.asyncio
    async def test_reconcile_batch_calls_correct_endpoint(self):
        """Test that reconcile_batch calls the correct API endpoint."""
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)

        queries = {"q0": ReconciliationQuery(query="Test", entity_type="Site")}
        mock_response = {"q0": {"result": []}}

        mock_http_client = AsyncMock()
        mock_response_obj = MagicMock()
        mock_response_obj.json = MagicMock(return_value=mock_response)
        mock_response_obj.raise_for_status = MagicMock()
        mock_http_client.post.return_value = mock_response_obj

        with patch.object(client, "_get_client", return_value=mock_http_client):
            await client.reconcile_batch(queries)

            # Verify correct endpoint was called
            mock_http_client.post.assert_called_once()
            call_args = mock_http_client.post.call_args
            assert call_args[0][0] == f"{RECONCILIATION_SERVICE_URL}/reconcile"

        await client.close()

    @pytest.mark.asyncio
    async def test_reconcile_batch_with_properties(self):
        """Test batch reconciliation with property filters."""
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)

        queries = {"q0": ReconciliationQuery(query="Site Name", entity_type="Site", properties=[{"pid": "latitude", "v": 60.0}])}

        mock_response = {"q0": {"result": [{"id": "site_1", "name": "Site Name", "score": 100.0, "match": True}]}}

        mock_http_client = AsyncMock()
        mock_response_obj = MagicMock()
        mock_response_obj.json = MagicMock(return_value=mock_response)
        mock_response_obj.raise_for_status = MagicMock()
        mock_http_client.post.return_value = mock_response_obj

        with patch.object(client, "_get_client", return_value=mock_http_client):
            result = await client.reconcile_batch(queries)

            assert len(result["q0"].candidates) == 1
            assert result["q0"].candidates[0].score == 100.0

        await client.close()


class TestReconciliationClientSuggestEntities:
    """Tests for ReconciliationClient.suggest_entities method."""

    @pytest.mark.asyncio
    async def test_suggest_entities_basic(self):
        """Test basic entity suggestion."""
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)

        mock_response = {
            "result": [
                {"id": "site_1", "name": "Site Alpha", "score": 90.0, "match": False},
                {"id": "site_2", "name": "Site Beta", "score": 85.0, "match": False},
            ]
        }

        mock_http_client = AsyncMock()
        mock_response_obj = MagicMock()
        mock_response_obj.json = MagicMock(return_value=mock_response)
        mock_response_obj.raise_for_status = MagicMock()
        mock_http_client.get.return_value = mock_response_obj

        with patch.object(client, "_get_client", return_value=mock_http_client):
            result = await client.suggest_entities(prefix="Site", limit=10)

            assert len(result) == 2
            assert isinstance(result[0], ReconciliationCandidate)
            assert result[0].id == "site_1"
            assert result[0].name == "Site Alpha"

        await client.close()

    @pytest.mark.asyncio
    async def test_suggest_entities_with_type_filter(self):
        """Test entity suggestion with type filter."""
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)

        mock_response = {"result": [{"id": "site_1", "name": "Test Site", "score": 95.0, "match": False}]}

        mock_http_client = AsyncMock()
        mock_response_obj = MagicMock()
        mock_response_obj.json = MagicMock(return_value=mock_response)
        mock_response_obj.raise_for_status = MagicMock()
        mock_http_client.get.return_value = mock_response_obj

        with patch.object(client, "_get_client", return_value=mock_http_client):
            result = await client.suggest_entities(prefix="Test", entity_type="Site", limit=5)

            assert len(result) == 1
            # Verify type parameter was passed
            mock_http_client.get.assert_called_once()
            call_args = mock_http_client.get.call_args
            assert call_args[1]["params"]["type"] == "Site"

        await client.close()

    @pytest.mark.asyncio
    async def test_suggest_entities_limit_enforcement(self):
        """Test that suggestion limit is enforced."""
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)

        # Return more results than limit
        mock_response = {"result": [{"id": f"site_{i}", "name": f"Site {i}", "score": 90.0 - i, "match": False} for i in range(20)]}

        mock_http_client = AsyncMock()
        mock_http_client.get.return_value = AsyncMock(json=lambda: mock_response, raise_for_status=lambda: None)

        with patch.object(client, "_get_client", return_value=mock_http_client):
            result = await client.suggest_entities(prefix="Site", limit=5)

            # Should be limited to 5
            assert len(result) == 5

        await client.close()

    @pytest.mark.asyncio
    async def test_suggest_entities_empty_results(self):
        """Test entity suggestion with no matches."""
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)

        mock_response = {"result": []}

        mock_http_client = AsyncMock()
        mock_response_obj = MagicMock()
        mock_response_obj.json = MagicMock(return_value=mock_response)
        mock_response_obj.raise_for_status = MagicMock()
        mock_http_client.get.return_value = mock_response_obj

        with patch.object(client, "_get_client", return_value=mock_http_client):
            result = await client.suggest_entities(prefix="NONEXISTENT")

            assert result == []

        await client.close()

    @pytest.mark.asyncio
    async def test_suggest_entities_http_error(self):
        """Test entity suggestion handles HTTP errors."""
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)

        mock_http_client = AsyncMock()
        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock(
            side_effect=httpx.HTTPStatusError("404 Not Found", request=MagicMock(), response=MagicMock())
        )
        mock_http_client.get.return_value = mock_response

        with patch.object(client, "_get_client", return_value=mock_http_client):
            with pytest.raises(httpx.HTTPStatusError):
                await client.suggest_entities(prefix="Test")

        await client.close()


class TestReconciliationClientEntityPreview:
    """Tests for ReconciliationClient.get_entity_preview method."""

    @pytest.mark.asyncio
    async def test_get_entity_preview_basic(self):
        """Test getting entity preview."""
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)

        mock_response = {"id": "site_123", "html": "<div>Site preview content</div>"}

        mock_http_client = AsyncMock()
        mock_response_obj = MagicMock()
        mock_response_obj.json = MagicMock(return_value=mock_response)
        mock_response_obj.raise_for_status = MagicMock()
        mock_http_client.get.return_value = mock_response_obj

        with patch.object(client, "_get_client", return_value=mock_http_client):
            result = await client.get_entity_preview(entity_id="site_123")

            assert result["id"] == "site_123"
            assert "html" in result
            assert "Site preview content" in result["html"]

        await client.close()

    @pytest.mark.asyncio
    async def test_get_entity_preview_calls_correct_endpoint(self):
        """Test that get_entity_preview calls correct endpoint."""
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)

        mock_response = {"id": "site_1", "html": "<div>Preview</div>"}

        mock_http_client = AsyncMock()
        mock_response_obj = MagicMock()
        mock_response_obj.json = MagicMock(return_value=mock_response)
        mock_response_obj.raise_for_status = MagicMock()
        mock_http_client.get.return_value = mock_response_obj

        with patch.object(client, "_get_client", return_value=mock_http_client):
            await client.get_entity_preview(entity_id="site_1")

            # Verify correct endpoint
            mock_http_client.get.assert_called_once()
            call_args = mock_http_client.get.call_args
            assert call_args[0][0] == f"{RECONCILIATION_SERVICE_URL}/flyout/entity"
            assert call_args[1]["params"]["id"] == "site_1"

        await client.close()

    @pytest.mark.asyncio
    async def test_get_entity_preview_http_error(self):
        """Test entity preview handles HTTP errors."""
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)

        mock_http_client = AsyncMock()
        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock(
            side_effect=httpx.HTTPStatusError("500 Server Error", request=MagicMock(), response=MagicMock())
        )
        mock_http_client.get.return_value = mock_response

        with patch.object(client, "_get_client", return_value=mock_http_client):
            with pytest.raises(httpx.HTTPStatusError):
                await client.get_entity_preview(entity_id="invalid_id")

        await client.close()


class TestReconciliationClientPortConfiguration:
    """Tests the client URL configuration with mocked HTTP calls."""

    @pytest.mark.asyncio
    async def test_reconcile_batch_with_port_8000(self):
        """Test batch reconciliation attempting to connect to port 8000."""
        client = ReconciliationClient(base_url="http://mute:8000/reconcile")

        queries = {"q0": ReconciliationQuery(query="Test Site", entity_type="Site", limit=3)}

        # This test verifies the client configuration, not actual connection
        # Mock the HTTP call to avoid dependency on running service
        mock_http_client = AsyncMock()
        mock_response_obj = MagicMock()
        mock_response_obj.json = MagicMock(
            return_value={"q0": {"result": [{"id": "site_1", "name": "Test Site", "score": 95.0, "match": True}]}}
        )
        mock_response_obj.raise_for_status = MagicMock()
        mock_http_client.post.return_value = mock_response_obj

        with patch.object(client, "_get_client", return_value=mock_http_client):
            result = await client.reconcile_batch(queries)

            # Verify the endpoint is constructed correctly for port 8000
            mock_http_client.post.assert_called_once()
            call_args = mock_http_client.post.call_args
            assert call_args[0][0] == "http://mute:8000/reconcile/reconcile"

            assert "q0" in result
            assert len(result["q0"].candidates) == 1

        await client.close()


class TestReconciliationClientServiceManifest:
    """Tests for ReconciliationClient.get_service_manifest method."""

    @pytest.fixture(autouse=True)
    def clear_service_manifest_cache(self, monkeypatch):
        monkeypatch.setattr(reconciliation_client_module, "_SERVICE_MANIFEST_CACHE", {})

    @pytest.mark.asyncio
    async def test_get_service_manifest_basic(self):
        """Test getting service manifest."""
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)

        mock_response = {
            "name": "SEAD Reconciliation Service",
            "identifierSpace": "http://sead.se/entity/",
            "schemaSpace": "http://sead.se/schema/",
            "defaultTypes": [
                {"id": "Site", "name": "Site"},
                {"id": "Taxon", "name": "Taxon"},
            ],
        }

        mock_http_client = AsyncMock()
        mock_response_obj = MagicMock()
        mock_response_obj.json = MagicMock(return_value=mock_response)
        mock_response_obj.raise_for_status = MagicMock()
        mock_http_client.get.return_value = mock_response_obj

        with patch.object(client, "_get_client", return_value=mock_http_client):
            result = await client.get_service_manifest()

            assert result["name"] == "SEAD Reconciliation Service"
            assert "defaultTypes" in result
            assert len(result["defaultTypes"]) == 2

        await client.close()

    @pytest.mark.asyncio
    async def test_get_service_manifest_calls_correct_endpoint(self):
        """Test that get_service_manifest calls correct endpoint."""
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)

        mock_response = {"name": "Test Service"}

        mock_http_client = AsyncMock()
        mock_response_obj = MagicMock()
        mock_response_obj.json = MagicMock(return_value=mock_response)
        mock_response_obj.raise_for_status = MagicMock()
        mock_http_client.get.return_value = mock_response_obj

        with patch.object(client, "_get_client", return_value=mock_http_client):
            await client.get_service_manifest()

            # Verify correct endpoint
            mock_http_client.get.assert_called_once()
            call_args = mock_http_client.get.call_args
            assert call_args[0][0] == f"{RECONCILIATION_SERVICE_URL}/reconcile"

        await client.close()

    @pytest.mark.asyncio
    async def test_get_service_manifest_http_error(self):
        """Test service manifest handles HTTP errors."""
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)

        mock_http_client = AsyncMock()
        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock(
            side_effect=httpx.HTTPStatusError("503 Service Unavailable", request=MagicMock(), response=MagicMock())
        )
        mock_http_client.get.return_value = mock_response

        with patch.object(client, "_get_client", return_value=mock_http_client):
            with pytest.raises(httpx.HTTPStatusError):
                await client.get_service_manifest()

        await client.close()

    @pytest.mark.asyncio
    async def test_get_service_manifest_cache_is_per_service_and_expires(self, monkeypatch):
        """Cache manifests across client instances for one service until the TTL expires."""
        monotonic = MagicMock(side_effect=[100, 101, 110, 111, 112, 131, 132])
        monkeypatch.setattr(reconciliation_client_module, "time", MagicMock(monotonic=monotonic))

        first_manifest = {"name": "First service"}
        other_manifest = {"name": "Other service"}
        refreshed_manifest = {"name": "Refreshed first service"}

        def make_response(manifest):
            response = MagicMock()
            response.json.return_value = manifest
            response.raise_for_status.return_value = None
            return response

        first_http_client = AsyncMock()
        first_http_client.get.return_value = make_response(first_manifest)
        other_http_client = AsyncMock()
        other_http_client.get.return_value = make_response(other_manifest)
        refreshed_http_client = AsyncMock()
        refreshed_http_client.get.return_value = make_response(refreshed_manifest)

        first_client = ReconciliationClient(base_url="http://first-service")
        cached_client = ReconciliationClient(base_url="http://first-service")
        other_client = ReconciliationClient(base_url="http://other-service")
        expired_client = ReconciliationClient(base_url="http://first-service")

        with (
            patch.object(first_client, "_get_client", new=AsyncMock(return_value=first_http_client)),
            patch.object(cached_client, "_get_client", new=AsyncMock()) as cached_get_client,
            patch.object(other_client, "_get_client", new=AsyncMock(return_value=other_http_client)),
            patch.object(expired_client, "_get_client", new=AsyncMock(return_value=refreshed_http_client)),
        ):
            assert await first_client.get_service_manifest() == first_manifest
            assert await cached_client.get_service_manifest() == first_manifest
            assert await other_client.get_service_manifest() == other_manifest
            assert await expired_client.get_service_manifest() == refreshed_manifest

        first_http_client.get.assert_awaited_once_with("http://first-service/reconcile")
        cached_get_client.assert_not_awaited()
        other_http_client.get.assert_awaited_once_with("http://other-service/reconcile")
        refreshed_http_client.get.assert_awaited_once_with("http://first-service/reconcile")


class TestRecordSelectionClient:
    """Tests for the Authority Service record-selection transport."""

    @pytest.fixture(autouse=True)
    def clear_selection_cache(self, monkeypatch):
        monkeypatch.setattr(reconciliation_client_module, "_RECORD_SELECTION_CACHE", {})

    @staticmethod
    def _descriptor(**overrides):
        payload = {
            "type": "feature_type",
            "search_supported": True,
            "identifier_search_supported": True,
            "browse_supported": True,
            "details_supported": True,
            "export_verification_supported": False,
            "id_base": "https://w3id.org/sead/id/",
            "id_path": "feature_type",
            "browse_max_rows": 500,
            "browse_max_bytes": 1048576,
            "interactive_search_max_results": 25,
            "display_fields": [{"name": "name", "source": "record", "label": "Name", "value_type": "string", "display": True}],
            "text_filter_fields": ["name"],
            "sort_fields": ["name", "target_id"],
            "field_filters": [{"field": "name", "operator": "contains_ci"}],
        }
        payload.update(overrides)
        return payload

    @staticmethod
    def _manifest(extension=None, types_path="/records/types"):
        payload = {
            "defaultTypes": [{"id": "feature_type", "name": "Feature type"}],
            "reconciliation": {"supportedTypes": ["feature_type"]},
            "extend": {"property_settings": []},
        }
        if extension is not None:
            payload["reconciliation"]["record_selection"] = extension
        elif types_path is not None:
            payload["reconciliation"]["record_selection"] = {"version": 1, "types_path": types_path}
        return payload

    @staticmethod
    def _response(payload, status_code=200):
        response = MagicMock()
        response.status_code = status_code
        response.json = MagicMock(return_value=payload)
        response.raise_for_status = MagicMock()
        return response

    def _client(self, manifest, responses):
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)
        http_client = AsyncMock()
        http_client.get.side_effect = [self._response(manifest), *responses]
        return client, http_client

    @pytest.mark.asyncio
    async def test_capabilities_are_parsed_from_the_versioned_extension(self):
        client, http_client = self._client(self._manifest(), [self._response({"types": [self._descriptor()]})])

        with patch.object(client, "_get_client", return_value=http_client):
            version, descriptors = await client.get_record_selection_capabilities(fresh=True)

        assert version == 1
        assert [descriptor.type for descriptor in descriptors] == ["feature_type"]
        assert descriptors[0].interactive_search_max_results == 25
        assert http_client.get.call_args_list[1][0][0] == f"{RECONCILIATION_SERVICE_URL}/records/types"

    @pytest.mark.asyncio
    async def test_missing_extension_is_a_protocol_error(self):
        client, http_client = self._client(self._manifest(extension=None, types_path=None), [])

        with patch.object(client, "_get_client", return_value=http_client):
            with pytest.raises(RecordSelectionProtocolError):
                await client.get_record_selection_capabilities(fresh=True)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "types_path",
        [
            "http://elsewhere.example/records/types",
            "//elsewhere.example/records/types",
            "records/types",
            "/records/../types",
            "/records/types?x=1",
        ],
    )
    async def test_cross_origin_or_malformed_types_paths_are_rejected(self, types_path):
        client, http_client = self._client(self._manifest(types_path=types_path), [])

        with patch.object(client, "_get_client", return_value=http_client):
            with pytest.raises(RecordSelectionProtocolError):
                await client.get_record_selection_capabilities(fresh=True)

        assert len(http_client.get.call_args_list) == 1

    @pytest.mark.asyncio
    @pytest.mark.parametrize("case", ["missing_types", "types_not_a_list", "invalid_descriptor", "duplicate_type"])
    async def test_malformed_capability_payloads_are_protocol_errors(self, case):
        payloads = {
            "missing_types": {},
            "types_not_a_list": {"types": "not-a-list"},
            "invalid_descriptor": {"types": [{"type": "feature_type"}]},
            "duplicate_type": {"types": [self._descriptor(), self._descriptor()]},
        }
        client, http_client = self._client(self._manifest(), [self._response(payloads[case])])

        with patch.object(client, "_get_client", return_value=http_client):
            with pytest.raises(RecordSelectionProtocolError):
                await client.get_record_selection_capabilities(fresh=True)

    @pytest.mark.asyncio
    async def test_capabilities_cache_can_be_bypassed(self):
        first = self._response({"types": [self._descriptor()]})
        second = self._response({"types": [self._descriptor(search_supported=False)]})
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)
        http_client = AsyncMock()
        http_client.get.side_effect = [self._response(self._manifest()), first, self._response(self._manifest()), second]

        with patch.object(client, "_get_client", return_value=http_client):
            await client.get_record_selection_capabilities(fresh=True)
            _, cached = await client.get_record_selection_capabilities()
            _, refreshed = await client.get_record_selection_capabilities(fresh=True)

        assert cached[0].search_supported is True
        assert refreshed[0].search_supported is False

    @pytest.mark.asyncio
    async def test_interactive_search_marks_the_request_and_returns_candidates(self):
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)
        http_client = AsyncMock()
        http_client.post.return_value = self._response(
            {"q0": {"result": [{"id": "https://w3id.org/sead/id/feature_type/7", "name": "Bronze Age", "score": 91.0}]}}
        )

        with patch.object(client, "_get_client", return_value=http_client):
            candidates = await client.search_records("feature_type", "bronze", 5, {"period": "Bronze Age"})

        assert [candidate.id for candidate in candidates] == ["https://w3id.org/sead/id/feature_type/7"]
        call = http_client.post.call_args
        assert call.args[0] == f"{RECONCILIATION_SERVICE_URL}/reconcile"
        assert call.kwargs["headers"] == {"X-Record-Selection": "interactive"}
        assert call.kwargs["json"] == {
            "queries": {
                "q0": {
                    "query": "bronze",
                    "type": "feature_type",
                    "limit": 5,
                    "properties": [{"pid": "period", "v": "Bronze Age"}],
                }
            }
        }

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("status_code", "payload", "error_class"),
        [
            (422, {"error": {"code": "unsupported_capability", "message": "disabled"}}, RecordSelectionUnsupportedError),
            (422, {"error": {"code": "invalid_request", "message": "bad"}}, RecordSelectionInvalidRequestError),
            (409, {"error": {"code": "too_large_to_browse", "message": "too large"}}, RecordSelectionTooLargeError),
            (503, {"error": {"code": "database_unavailable", "message": "down"}}, RecordSelectionUnavailableError),
        ],
    )
    async def test_search_errors_keep_their_distinct_meanings(self, status_code, payload, error_class):
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)
        http_client = AsyncMock()
        http_client.post.return_value = self._response(payload, status_code)

        with patch.object(client, "_get_client", return_value=http_client):
            with pytest.raises(error_class):
                await client.search_records("feature_type", "bronze", 5)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("payload", [{}, {"q1": {"result": []}}, {"q0": {"result": "no"}}, {"q0": {"result": [{"name": "x"}]}}])
    async def test_malformed_search_payloads_are_protocol_errors(self, payload):
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)
        http_client = AsyncMock()
        http_client.post.return_value = self._response(payload)

        with patch.object(client, "_get_client", return_value=http_client):
            with pytest.raises(RecordSelectionProtocolError):
                await client.search_records("feature_type", "bronze", 5)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("failure", [httpx.ConnectError("refused"), httpx.TimeoutException("timeout")])
    async def test_search_connection_failures_are_unavailable(self, failure):
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)
        http_client = AsyncMock()
        http_client.post.side_effect = failure

        with patch.object(client, "_get_client", return_value=http_client):
            with pytest.raises(RecordSelectionUnavailableError):
                await client.search_records("feature_type", "bronze", 5)

    @pytest.mark.asyncio
    async def test_details_returns_one_typed_record(self):
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)
        http_client = AsyncMock()
        http_client.get.return_value = self._response(
            {
                "item": {
                    "id": "https://w3id.org/sead/id/feature_type/42",
                    "target_id": 42,
                    "type": "feature_type",
                    "name": "Exact",
                    "fields": {},
                }
            }
        )

        with patch.object(client, "_get_client", return_value=http_client):
            record = await client.get_record_details("feature_type", 42)

        assert record.target_id == 42
        assert http_client.get.call_args.args[0] == f"{RECONCILIATION_SERVICE_URL}/records/feature_type/details"
        assert http_client.get.call_args.kwargs["params"] == {"target_id": "42"}

    @pytest.mark.asyncio
    async def test_details_not_found_is_distinct_from_a_failure(self):
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)
        http_client = AsyncMock()
        http_client.get.return_value = self._response({"error": {"code": "record_not_found", "message": "No record exists"}}, 404)

        with patch.object(client, "_get_client", return_value=http_client):
            with pytest.raises(RecordSelectionNotFoundError):
                await client.get_record_details("feature_type", 99)

    @pytest.mark.asyncio
    async def test_complete_list_is_accepted(self):
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)
        http_client = AsyncMock()
        http_client.get.return_value = self._response(
            {
                "items": [
                    {"id": "https://w3id.org/sead/id/feature_type/1", "target_id": 1, "type": "feature_type", "name": "A", "fields": {}}
                ],
                "completeness": "complete",
            }
        )

        with patch.object(client, "_get_client", return_value=http_client):
            records, completeness = await client.list_records("feature_type")

        assert [record.target_id for record in records] == [1]
        assert completeness == "complete"

    @pytest.mark.asyncio
    async def test_too_large_list_raises_without_partial_items(self):
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)
        http_client = AsyncMock()
        http_client.get.return_value = self._response({"error": {"code": "too_large_to_browse", "message": "too large"}}, 409)

        with patch.object(client, "_get_client", return_value=http_client):
            with pytest.raises(RecordSelectionTooLargeError):
                await client.list_records("feature_type")

    @pytest.mark.asyncio
    @pytest.mark.parametrize("payload", [{"items": []}, {"items": [], "completeness": "partial"}, {"items": "no"}])
    async def test_incomplete_or_malformed_lists_are_protocol_errors(self, payload):
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)
        http_client = AsyncMock()
        http_client.get.return_value = self._response(payload)

        with patch.object(client, "_get_client", return_value=http_client):
            with pytest.raises(RecordSelectionProtocolError):
                await client.list_records("feature_type")


class TestReconciliationClientRecordValues:
    """Reading one record's values from the Authority Service flyout response."""

    MANIFEST = {"identifierSpace": "https://w3id.org/sead/id/"}

    @staticmethod
    def _status_error(status_code: int) -> httpx.HTTPStatusError:
        request = httpx.Request("GET", f"{RECONCILIATION_SERVICE_URL}/flyout/entity")
        return httpx.HTTPStatusError("secret service text", request=request, response=httpx.Response(status_code, request=request))

    async def _get_values(self, *, manifest: dict | None = None, **preview) -> tuple[dict, AsyncMock]:
        client = ReconciliationClient(base_url=RECONCILIATION_SERVICE_URL)
        preview_mock = AsyncMock(**preview)
        manifest_mock = AsyncMock(return_value=self.MANIFEST if manifest is None else manifest)
        with patch.object(client, "get_service_manifest", manifest_mock), patch.object(client, "get_entity_preview", preview_mock):
            return await client.get_record_values("site", 5112), preview_mock

    @pytest.mark.asyncio
    async def test_returns_the_json_values_for_the_record_uri(self):
        values, preview = await self._get_values(return_value={"id": "x", "html": "<div/>", "json": {"ID": 5112}})

        assert values == {"ID": 5112}
        preview.assert_awaited_once_with("https://w3id.org/sead/id/site/5112")

    @pytest.mark.asyncio
    async def test_reports_a_service_without_record_values(self):
        with pytest.raises(RecordSelectionUnsupportedError, match="does not provide record values"):
            await self._get_values(return_value={"id": "x", "html": "<div/>"})

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("status_code", "expected"),
        [(400, RecordSelectionNotFoundError), (500, RecordSelectionUnavailableError), (404, RecordSelectionProtocolError)],
    )
    async def test_translates_response_statuses(self, status_code, expected):
        with pytest.raises(expected) as raised:
            await self._get_values(side_effect=self._status_error(status_code))

        assert "secret service text" not in str(raised.value)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("failure", [httpx.ConnectError("secret"), httpx.TimeoutException("secret")])
    async def test_reports_an_unreachable_service(self, failure):
        with pytest.raises(RecordSelectionUnavailableError) as raised:
            await self._get_values(side_effect=failure)

        assert "secret" not in str(raised.value)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("manifest", "preview"),
        [
            ({}, {"return_value": {"json": {}}}),
            (None, {"side_effect": ValueError("not JSON")}),
            (None, {"return_value": {"json": ["not", "an", "object"]}}),
            (None, {"return_value": ["not", "an", "object"]}),
        ],
    )
    async def test_rejects_unreadable_responses(self, manifest, preview):
        with pytest.raises(RecordSelectionProtocolError):
            await self._get_values(manifest=manifest, **preview)
