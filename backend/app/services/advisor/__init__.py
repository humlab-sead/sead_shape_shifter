"""The AI Project Advisor: answers questions about one project with a self-hosted language model."""

import os

# Pydantic AI prints a banner on the first run and may contact its own server to look for updates.
# Set here so that both are off before any module in this package imports it.
os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
os.environ.setdefault("PYDANTIC_AI_NO_VERSION_CHECK", "1")
