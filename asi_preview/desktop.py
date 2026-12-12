"""Offline, synthetic MGX → ASI preview. No network or order functionality."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile

from asi_core import (
    ASIMGXGateway, Ed25519ProposalAuthenticator, Ed25519ProposalSigner,
    Ed25519TrustedReviewer, EvidenceLabel, MGXReadOnlyAdapter,
    SQLiteCouncilJournal, SQLiteNonceStore, SpecialistAccessBoundary,
    SpecialistGrant, SpecialistRegistry, review_mgx_packet,
)
from asi_core.mgx_export import MGXEvidenceMaterial, sign_central_dossier
from mgx.think_tank import CentralDossier, EvidencePacket, Stance, synthesize_dossier


def run_demo():
    now = datetime.now(timezone.utc)
    stamp = now.isoformat()
    departments = ("D01", "D02", "D03")
    packets = tuple(
        EvidencePacket(f"packet-{name}", name, f"role-{name}", Stance.NEUTRAL,
                       (f"evidence-{name}",), ("synthetic",), "preview-v1", stamp, "PASS")
        for name in departments
    )
    dossier: CentralDossier = synthesize_dossier(
        dossier_id="mgx-asi-preview", instrument_id="EURUSD", hall_id="H01",
        as_of_utc=stamp, packets=packets, required_departments=departments,
        minimum_evidence_packets=3,
    )
    signer, public = Ed25519ProposalSigner.generate("MGX", "preview-mgx")
    packet, envelope = sign_central_dossier(
        dossier, tuple(MGXEvidenceMaterial(
            item, "synthetic", EvidenceLabel.OBSERVED, stamp, f"Synthetic fixture: {item}",
        ) for item in dossier.evidence_ids),
        signer=signer, asset_class="FOREX", nonce="preview-mgx",
    )
    capabilities = frozenset({"evidence:read", "analysis:propose"})
    registry = SpecialistRegistry(capabilities)
    registry.register("MGX", capabilities)
    boundary = SpecialistAccessBoundary(registry, (SpecialistGrant(
        "MGX", capabilities, frozenset({"market:forex:EURUSD"}),
        frozenset(dossier.evidence_ids),
    ),))
    reviewers, reviewer_keys, signed_reviews = {}, {}, []
    for name, position in (("technical", "SUPPORT"), ("risk", "CHALLENGE")):
        reviewer, key = Ed25519ProposalSigner.generate(name, f"key-{name}")
        reviewer_keys[(name, f"key-{name}")] = key
        reviewers[name] = Ed25519TrustedReviewer(name, position)
        signed_reviews.append(reviewer.sign(
            packet.packet_id, f"nonce-{name}", stamp, f"Synthetic {name} review",
            tuple(dossier.evidence_ids),
        ))
    receipt_signer, _ = Ed25519ProposalSigner.generate("ASI_CORE", "preview-asi")
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        nonce_path = str(root / "nonces.sqlite")
        store = SQLiteNonceStore(nonce_path)
        journal = SQLiteCouncilJournal(str(root / "council.sqlite"))

        def review(nonces):
            auth = Ed25519ProposalAuthenticator({("MGX", "preview-mgx"): public},
                                                nonce_store=nonces, clock=lambda: now)
            gateway = ASIMGXGateway(MGXReadOnlyAdapter(boundary, clock=lambda: now),
                                    mgx_authenticator=auth, asi_signer=receipt_signer,
                                    clock=lambda: now)
            return review_mgx_packet(
                packet, envelope, signed_reviews, gateway=gateway,
                reviewer_authenticator=Ed25519ProposalAuthenticator(
                    reviewer_keys, nonce_store=nonces, clock=lambda: now,
                ), trusted_reviewers=reviewers, journal=journal,
            )

        try:
            try:
                result = review(store)
            finally:
                store.close()
            reopened = SQLiteNonceStore(nonce_path)
            try:
                repeated = review(reopened)
            finally:
                reopened.close()
            records = journal.records()
            chain_ok = journal.verify() and len(records) == 1
        finally:
            journal.close()

    council = result.council_intake
    status = council.result.status if council and council.result else "REVIEW_FAILED"
    no_execution = (not result.execution_authorized and not repeated.execution_authorized
                    and result.gateway_response is not None
                    and not result.gateway_response.execution_authorized)
    replay_rejected = (
        not repeated.accepted and repeated.gateway_response is not None
        and "REPLAY_DETECTED" in repeated.gateway_response.reason
    )
    if not (result.accepted and result.durable and status == "CONFLICTED"
            and chain_ok and replay_rejected and no_execution):
        raise RuntimeError(f"Offline verification failed: {result.reason}; {repeated.reason}")
    return dict(schema="mgx-asi-offline-review-v1", synthetic=True, generated_at_utc=stamp,
                instrument="EURUSD", council_status=status, durable_record=True,
                journal_verified=chain_ok, replay_rejected=replay_rejected,
                execution_authorized=False)


def save(path, report):
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


def gui():
    import tkinter as tk
    from tkinter import filedialog, messagebox
    root = tk.Tk()
    root.title("MGX + ASI | Offline Preview")
    root.minsize(420, 240)
    status = tk.StringVar(value="Synthetic data only. No broker, credentials or orders.")
    tk.Label(root, text="MGX + ASI Offline Review", font=("Segoe UI", 18)).pack(pady=20)
    tk.Label(root, textvariable=status, wraplength=390, justify="left").pack(pady=12)

    def run():
        try:
            report = run_demo()
            status.set("Review: CONFLICTED\nRepeated request: blocked\nOrders: disabled")
            target = filedialog.asksaveasfilename(
                defaultextension=".json", initialfile="mgx-asi-offline-report.json",
                filetypes=[("JSON report", "*.json")],
            )
            if target:
                save(Path(target), report)
        except (OSError, ValueError, RuntimeError) as exc:
            messagebox.showerror("Preview failed", str(exc))

    tk.Button(root, text="Run offline demo and save report", command=run).pack(pady=12)
    root.mainloop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, help="Run offline and write a synthetic JSON report")
    options = parser.parse_args()
    if options.report is None:
        gui()
    else:
        save(options.report, run_demo())
