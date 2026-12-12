"""Owner-operated synthetic preview. No MT5 files, orders or installer access."""
import argparse
from datetime import datetime, timezone
from pathlib import Path
from threading import Thread

from mgx.mobile_lan import MobileLANServer
from mgx.mobile_pairing import PairingDenied, PairingRegistry


def demo_snapshot(scope):
    return dict(installation_id=scope.installation_id, owner_id=scope.owner_id,
                account_ref=scope.account_ref, source="SYNTHETIC_FIXTURE",
                as_of_utc=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                currency="USD", balance=10000, equity=10023, used_margin=100,
                free_margin=9923, open_positions=[dict(symbol="EURUSD", side="BUY",
                                                        volume=0.1, unrealized_pnl=23)],
                recent_closed=[], risk_used=0)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--private-ip", required=True, help="Local RFC1918 IPv4 on the trusted LAN")
    cli.add_argument("--port", type=int, default=9443)
    cli.add_argument("--cert", type=Path, required=True)
    cli.add_argument("--key", type=Path, required=True)
    cli.add_argument("--state-dir", type=Path, required=True, help="Private directory owned by the desktop user")
    args = cli.parse_args(argv)
    args.state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = PairingRegistry(args.state_dir / "pairing.sqlite")
    owner, installation = "preview-owner", "preview-workstation"
    db.register_installation(owner_id=owner, installation_id=installation, account_ref="synthetic-demo")
    with MobileLANServer(args.private_ip, args.port, certfile=args.cert, keyfile=args.key,
                         registry=db, read_snapshot=demo_snapshot) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        print("Synthetic preview. No broker connection, no EA installation.")
        print("Local commands: pair, allow DEVICE_ID, disable DEVICE_ID, revoke DEVICE_ID, quit")
        try:
            while True:
                parts = input("mgx> ").strip().split()
                if parts == ["quit"]:
                    break
                if parts == ["pair"]:
                    code = db.issue_invite(owner_id=owner, installation_id=installation,
                                           endpoint=server.endpoint, tls_fingerprint_sha256=server.pin)
                    print("One-time code (2 minutes). Use only on your own phone:")
                    print(code.to_qr_payload())
                    continue
                try:
                    if len(parts) == 2 and parts[0] == "revoke":
                        db.revoke_device(owner_id=owner, device_id=parts[1])
                    elif len(parts) == 2 and parts[0] in ("allow", "disable"):
                        db.set_update_permission(owner_id=owner, device_id=parts[1],
                                                 allowed=parts[0] == "allow")
                    else:
                        print("Unknown command.")
                        continue
                    print("Saved.")
                except PairingDenied:
                    print("Device not available for this owner.")
        except (KeyboardInterrupt, EOFError):
            pass
        finally:
            server.shutdown()


if __name__ == "__main__":
    main()
