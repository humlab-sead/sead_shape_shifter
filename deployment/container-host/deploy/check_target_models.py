"""Check that the application can read a set of target models.

``sync-to-deploy`` runs this file inside the deployed container, with the container's
own application code, before it copies target models to the host. The models arrive
as a tar archive on standard input. Nothing is written.

The check is the one the application makes before it compares a project with a model:
the file must match the model format and pass the specification check. It says nothing
about whether projects conform to the model.

Exit status: 0 when every model can be read, 3 when one cannot (one line for each is
printed). Any other status means the check itself failed.
"""

import sys
import tarfile

import yaml

from src.target_model.models import TargetModel
from src.target_model.spec_validator import TargetModelSpecValidator

EXIT_UNREADABLE = 3


def find_problem(content: bytes) -> str | None:
    """Return why the application cannot use a model, or None when it can."""
    try:
        issues = TargetModelSpecValidator().validate(TargetModel.model_validate(yaml.safe_load(content)))
    except (ValueError, yaml.YAMLError) as exc:
        # The first three lines hold the number of errors, the first field, and its error.
        return " ".join(line.strip() for line in str(exc).splitlines()[:3])
    return issues[0].message if issues else None


def main() -> int:
    """Read the models from standard input, print problems, and return the exit status."""
    checked, failed = 0, 0
    with tarfile.open(fileobj=sys.stdin.buffer, mode="r|") as archive:
        for member in archive:
            file = archive.extractfile(member)
            if file is None:
                continue
            checked += 1
            problem = find_problem(file.read())
            if problem:
                failed += 1
                print(f"  - {member.name}: {problem}")
    if not checked:
        print("no target models received", file=sys.stderr)
        return 1
    return EXIT_UNREADABLE if failed else 0


if __name__ == "__main__":
    sys.exit(main())
