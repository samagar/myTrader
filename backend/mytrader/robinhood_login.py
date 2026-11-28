"""Sign in to Robinhood once, in your own browser:   python -m mytrader.robinhood_login

Shows the requested scopes and needs a typed `yes` first. This program never sees your password.
Tokens go to the macOS Keychain. The dashboard only uses and refreshes them, and never signs in.
With --forget, removes everything stored and exits. Signing in again then starts from nothing.
"""
import argparse
import asyncio
import sys

from mytrader.config import load_settings
from mytrader.providers.robinhood_auth import KeychainTokenStorage, forget, interactive_session, redirect_uri
from mytrader.providers.robinhood_mcp import exception_leaves


async def sign_in(callback_port: int) -> list[str]:
    """Runs the sign-in and returns the granted scope names."""
    storage = KeychainTokenStorage(redirect_uri(callback_port), background=False)
    async with interactive_session(storage, callback_port) as session:
        await session.initialize()
    if storage.granted_scopes is None:
        raise RuntimeError("Sign-in finished without a token.")
    return storage.granted_scopes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--forget", action="store_true", help="remove stored Robinhood data and exit")
    args = parser.parse_args(argv or [])
    try:
        if args.forget:
            forget()
            print("Stored Robinhood credentials removed from the Keychain.")
            return 0
        scopes = asyncio.run(sign_in(load_settings().robinhood.callback_port))
    except KeyboardInterrupt:
        print("Interrupted.", file=sys.stderr)
        return 130
    except BaseException as exc:  # type names only: messages may carry token material
        names = ", ".join(sorted({type(e).__name__ for e in exception_leaves(exc)}))
        print(f"Sign-in failed: {names}", file=sys.stderr)
        return 1
    print("Signed in. Token stored in the Keychain. Granted scopes:", ", ".join(scopes) or "(none named)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
