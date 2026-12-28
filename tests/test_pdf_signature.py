"""Synthetic PDF-shaped fixtures signed by a throwaway CA; no real judgment is involved."""

import hashlib
from datetime import datetime, timedelta, timezone

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs7
from cryptography.x509.oid import NameOID

from lexagent.legal_research import LegalResearchEngine
from lexagent.pdf_signature import Trust, india_pki, signature_report, verify_signature

NOW = datetime.now(timezone.utc)


def _cert(name, key, issuer=None, *, ca=False, days=30, usage=None):
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    issuer_cert, issuer_key = issuer or (None, key)
    builder = (x509.CertificateBuilder().subject_name(subject)
            .issuer_name(issuer_cert.subject if issuer_cert else subject)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(NOW - timedelta(days=1)).not_valid_after(NOW + timedelta(days=days))
            .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True))
    if usage:
        builder = builder.add_extension(usage, critical=True)
    return builder.sign(issuer_key, hashes.SHA256())


def _key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


ROOT_KEY, LEAF_KEY = _key(), _key()
ROOT = _cert("Synthetic Root", ROOT_KEY, ca=True, days=365)
LEAF = _cert("Synthetic Signer", LEAF_KEY, (ROOT, ROOT_KEY))
TRUST = Trust([ROOT])


def signed_pdf(kind="detached", signed_at=NOW, signer=LEAF):
    width = 8000
    head = (f"%PDF-1.7\nSYNTHETIC FIXTURE\n/M (D:{signed_at:%Y%m%d%H%M%S}Z) "
            "/ByteRange [0 AAAAAAAA BBBBBBBB CCCCCCCC] /Contents ")
    tail = "\ntrailer\n%%EOF\n"
    length, resume = len(head), len(head) + width + 2
    header = (head.replace("AAAAAAAA", f"{length:08d}").replace("BBBBBBBB", f"{resume:08d}")
              .replace("CCCCCCCC", f"{len(tail):08d}"))
    content = (header + tail).encode()
    builder = pkcs7.PKCS7SignatureBuilder().add_signer(signer, LEAF_KEY, hashes.SHA256())
    options = [pkcs7.PKCS7Options.Binary, pkcs7.PKCS7Options.NoAttributes]
    if kind == "detached":
        builder, options = builder.set_data(content), [*options, pkcs7.PKCS7Options.DetachedSignature]
    else:
        builder = builder.set_data(hashlib.sha1(content).digest())
    der = builder.sign(serialization.Encoding.DER, options)
    return f"{header}<{der.hex().ljust(width, '0')}>{tail}".encode()


@pytest.mark.parametrize("kind", ["detached", "sha1"])
def test_valid_signature_and_every_tampering_is_rejected(kind):
    pdf = signed_pdf(kind)
    good = verify_signature(pdf, TRUST)
    assert good["valid"], good["detail"]
    altered = pdf.replace(b"SYNTHETIC", b"XYNTHETIC")
    assert not verify_signature(altered, TRUST)["valid"]
    assert "added after signing" in verify_signature(pdf + b"1 0 obj (new) endobj", TRUST)["detail"]


def test_untrusted_root_expiry_and_unsigned_are_rejected():
    other = _key()
    stranger = Trust([_cert("Other Root", other, ca=True)])
    assert "does not chain" in verify_signature(signed_pdf(), stranger)["detail"]
    late = signed_pdf(signed_at=NOW + timedelta(days=90))
    assert "outside certificate validity" in verify_signature(late, TRUST)["detail"]
    assert verify_signature(b"%PDF-1.7\nnothing\n", TRUST) == {
        "present": False, "valid": False, "detail": "No embedded signature"}


def test_leading_whitespace_never_turns_into_an_as_served_pass():
    report = signature_report(b" \n" * 12 + signed_pdf(), TRUST)
    assert report["as_served"]["valid"] is False
    assert report["diagnostic_without_leading_whitespace"]["valid"] is True
    assert "diagnostic_without_leading_whitespace" not in signature_report(signed_pdf(), TRUST)


def test_pinned_india_root_is_the_published_certificate():
    fingerprint = india_pki().roots[0].fingerprint(hashes.SHA256()).hex()
    assert fingerprint == "9a3fd3176798e842ddcb12c262f11cfacca70a8b84c6ea6fda30842a95a94cd8"


def test_verification_records_signature_evidence_without_confirming_authenticity(tmp_settings, tmp_db, tmp_path):
    engine = LegalResearchEngine(tmp_settings, tmp_db)
    record = engine.register_sample_judgment(
        case_title="Synthetic signature record", citation="[Sample Citation] signature",
        court_name="Synthetic court", summary="synthetic fixture, not a real judgment", statutes=[])
    original = tmp_path / "synthetic.pdf"
    original.write_bytes(signed_pdf())
    tmp_db.execute("UPDATE judgments SET is_sample=0, lifecycle_status='pending_verification', "
                   "local_pdf_path=?, pdf_url='https://www.sci.gov.in/synthetic.pdf' WHERE id=?",
                   (str(original), record["id"]))
    verification = engine.verify_judgment(record["id"])["judgment"]["verification"]
    assert verification["signature"]["as_served"]["present"] is True
    assert verification["signature"]["as_served"]["valid"] is False  # throwaway CA, not CCA India
    assert verification["signature_status"] == "failed"
    assert verification["authenticity_confirmed"] is False
    assert original.read_bytes().startswith(b"%PDF-")


def test_sha1_binding_is_disclosed_and_encryption_certificates_are_refused():
    assert "SHA-1" in verify_signature(signed_pdf("sha1"), TRUST)["detail"]
    assert "SHA-1" not in verify_signature(signed_pdf("detached"), TRUST)["detail"]
    encrypt_only = x509.KeyUsage(False, False, True, False, False, False, False, False, False)
    signer = _cert("Encryption only", LEAF_KEY, (ROOT, ROOT_KEY), usage=encrypt_only)
    assert "not issued for signing" in verify_signature(signed_pdf(signer=signer), TRUST)["detail"]
