"""Try a bilingual, revocable Course 0 sample locally. Never use real learner data."""

import argparse
import sqlite3
import webbrowser
from contextlib import closing
from pathlib import Path

from .completion import Pilot
from .completion_demo import Complete
from .documents import Samples
from .verification import VerificationServer

DIRECTORY = Path(__file__).resolve().parents[1] / ".local" / "completion-demo"
SUBJECT = "synthetic"
PORT = 8765


def Run(action: str, open_download: bool = False) -> None:
    """Perform exactly one explicit operation on the synthetic local fixture."""

    service = Pilot()
    DIRECTORY.mkdir(parents=True, exist_ok=True)

    with closing(sqlite3.connect(DIRECTORY / "samples.db", check_same_thread=False)) as database:
        samples = Samples(database, service, f"http://127.0.0.1:{PORT}")

        if action in ("issue", "replace"):
            result = Complete(service, SUBJECT)

            if action == "issue":
                samples.Issue(SUBJECT, result.decision_id, requested=True)

            else:
                samples.Replace(SUBJECT, result.decision_id, samples.Current(SUBJECT), requested=True)

        elif action == "revoke":
            samples.Revoke(SUBJECT, samples.Current(SUBJECT))

        elif action == "download":
            pdf = samples.Download(SUBJECT)

            with (DIRECTORY / "sample.pdf").open("xb") as target:
                target.write(pdf)

        elif action == "serve":
            with VerificationServer(PORT, samples.Verify, lambda: samples.Download(SUBJECT)) as server:
                if open_download:
                    samples.Download(SUBJECT)
                    webbrowser.open(server.download_url)

                print("Local verification ready. Press Ctrl+C to stop.")

                try:
                    server.serve_forever()

                except KeyboardInterrupt:
                    return

        else:
            raise ValueError("Unknown action")


def Main() -> None:
    """Keep local references out of command arguments and console output."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("issue", "replace", "revoke", "download", "serve"))
    parser.add_argument("--open-download", action="store_true", help="Open the private download in your browser.")
    args = parser.parse_args()

    if args.open_download and args.action != "serve":
        parser.error("--open-download requires serve")

    try:
        Run(args.action, args.open_download)

    except FileExistsError:
        parser.error("Move the previous .local/completion-demo/sample.pdf before another download.")

    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    Main()
