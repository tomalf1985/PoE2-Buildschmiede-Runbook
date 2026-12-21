"""Entry point of the Velopack build: lets Velopack handle its install and update hooks, then starts the Runbook.

Velopack starts the app with its own arguments while installing, updating and uninstalling. velopack.App().run()
handles those and exits; for an ordinary start it returns at once and the Runbook starts as usual.
"""

import velopack


def run() -> int:
    velopack.App().run()
    from poe2_standalone_overlay import main

    return main()


if __name__ == "__main__":
    raise SystemExit(run())
