"""PDF signature evidence against the CCA India root. Revocation is not checked and signing time is self-declared.

A valid result names the signer. It does not show that this person may sign judgments: any holder of a
certificate under the root would also pass.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from asn1crypto import cms
from cryptography import x509
from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.x509.oid import NameOID

CERTS = Path(__file__).parent / "certs"
MAX_CHAIN = 6


@dataclass(frozen=True)
class Trust:
    roots: Sequence[x509.Certificate]
    intermediates: Sequence[x509.Certificate] = ()


def _load(name: str) -> List[x509.Certificate]:
    return x509.load_pem_x509_certificates((CERTS / name).read_bytes())


def india_pki() -> Trust:
    # Root from cca.gov.in; intermediates cover signers that embed only their own certificate.
    return Trust(_load("cca-india-2022.pem"), _load("dsc-intermediates.pem"))


class _Failed(Exception):
    pass


def _signing_time(pdf: bytes, signer: cms.SignerInfo) -> datetime:
    for attr in signer["signed_attrs"] if signer["signed_attrs"].native else []:
        if attr["type"].native == "signing_time":
            return attr["values"][0].native
    found = re.findall(rb"/M\s*\(D:(\d{14})(?:(Z)|([+-])(\d{2})'?(\d{2}))?", pdf)
    if not found:
        raise _Failed("No signing time is recorded")
    stamp, _, sign, hours, minutes = found[-1]
    offset = timedelta(hours=int(hours or 0), minutes=int(minutes or 0))
    zone = timezone(-offset if sign == b"-" else offset)
    return datetime.strptime(stamp.decode(), "%Y%m%d%H%M%S").replace(tzinfo=zone)


def _verify_bytes(cert: x509.Certificate, signature: bytes, data: bytes, algorithm: hashes.HashAlgorithm) -> None:
    key = cert.public_key()
    if isinstance(key, rsa.RSAPublicKey):
        key.verify(signature, data, padding.PKCS1v15(), algorithm)
    elif isinstance(key, ec.EllipticCurvePublicKey):
        key.verify(signature, data, ec.ECDSA(algorithm))
    else:
        raise _Failed("Unsupported signer key type")


def _is_issuer(issuer: x509.Certificate, cert: x509.Certificate) -> bool:
    try:
        if not issuer.extensions.get_extension_for_class(x509.BasicConstraints).value.ca:
            return False
        cert.verify_directly_issued_by(issuer)
        return True
    except (x509.ExtensionNotFound, InvalidSignature, ValueError, TypeError):
        return False


def _chain(leaf: x509.Certificate, embedded: List[x509.Certificate], trust: Trust) -> Optional[List[x509.Certificate]]:
    chain = [leaf]
    while len(chain) < MAX_CHAIN:
        current = chain[-1]
        root = next((r for r in trust.roots if _is_issuer(r, current)), None)
        if root:
            return chain + [root]
        parent = next((c for c in [*embedded, *trust.intermediates] if c not in chain and _is_issuer(c, current)), None)
        if not parent:
            return None
        chain.append(parent)
    return None


def _check(pdf: bytes, trust: Trust) -> str:
    ranges = re.findall(rb"/ByteRange\s*\[\s*(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s*\]", pdf)
    start, length, resume, rest = map(int, ranges[-1])
    contents = pdf[length:resume]
    if start != 0 or not re.fullmatch(rb"<[0-9a-fA-F\s]+>", contents):
        raise _Failed("Signed byte range is malformed")
    if pdf[resume + rest:].strip():
        raise _Failed("Content was added after signing")
    signed = pdf[:length] + pdf[resume:resume + rest]

    blob = bytes.fromhex(re.sub(rb"[^0-9a-fA-F]", b"", contents).decode())
    signed_data = cms.ContentInfo.load(blob, strict=False)["content"]
    signer = signed_data["signer_infos"][0]
    embedded = [x509.load_der_x509_certificate(c.chosen.dump()) for c in signed_data["certificates"]]
    wanted = signer["sid"].chosen
    leaf = next((c for c in embedded if signer["sid"].name == "issuer_and_serial_number"
                 and c.serial_number == wanted["serial_number"].native), None)
    if leaf is None:
        raise _Failed("Signer certificate is not embedded")

    content = signed_data["encap_content_info"]["content"].native
    weak = ""
    if content is None:
        content = signed
    elif content != hashlib.sha1(signed).digest():  # adbe.pkcs7.sha1 signs a digest of the document
        raise _Failed("Document was altered: digest does not match")
    else:
        weak = "; document is bound only by SHA-1, which is open to collision attacks"

    name = signer["digest_algorithm"]["algorithm"].native
    algorithm = {"sha1": hashes.SHA1, "sha256": hashes.SHA256, "sha384": hashes.SHA384, "sha512": hashes.SHA512}.get(name)
    if not algorithm:
        raise _Failed(f"Unsupported digest algorithm {name}")
    if signer["signed_attrs"].native:
        digests = [a["values"][0].native for a in signer["signed_attrs"] if a["type"].native == "message_digest"]
        if digests != [hashlib.new(name, content).digest()]:
            raise _Failed("Document was altered: digest does not match")
        # Signed attributes are signed as a SET, not with their implicit [0] tag.
        content = b"\x31" + signer["signed_attrs"].dump()[1:]
    _verify_bytes(leaf, signer["signature"].native, content, algorithm())

    try:
        usage = leaf.extensions.get_extension_for_class(x509.KeyUsage).value
    except x509.ExtensionNotFound:
        usage = None
    if usage and not (usage.digital_signature or usage.content_commitment):
        raise _Failed("Signer certificate is not issued for signing")

    who = ", ".join(a.value for oid in (NameOID.COMMON_NAME, NameOID.ORGANIZATION_NAME)
                    for a in leaf.subject.get_attributes_for_oid(oid))
    chain = _chain(leaf, embedded, trust)
    if not chain:
        raise _Failed(f"Signed by {who}, but the certificate does not chain to the trusted root")
    when = _signing_time(pdf, signer)
    for cert in chain:
        if not cert.not_valid_before_utc <= when <= cert.not_valid_after_utc:
            raise _Failed(f"Signed by {who} on {when.date()}, outside certificate validity "
                          f"(ended {cert.not_valid_after_utc.date()})")
    return f"{who}; chains to {chain[-1].subject.rfc4514_string()}; signed {when.date()}{weak}"


def verify_signature(pdf: bytes, trust: Optional[Trust] = None) -> Dict[str, Any]:
    """Judge exactly the bytes given."""
    if b"/ByteRange" not in pdf:
        return {"present": False, "valid": False, "detail": "No embedded signature"}
    try:
        return {"present": True, "valid": True, "detail": _check(pdf, trust or india_pki())}
    except _Failed as exc:
        return {"present": True, "valid": False, "detail": str(exc)}
    except InvalidSignature:
        return {"present": True, "valid": False, "detail": "Signature does not match the document"}
    except (ValueError, TypeError, KeyError, IndexError, UnsupportedAlgorithm) as exc:
        return {"present": True, "valid": False, "detail": f"Signature could not be parsed: {type(exc).__name__}"}


def signature_report(original: bytes, trust: Optional[Trust] = None) -> Dict[str, Any]:
    """Evidence for reviewers. Only `as_served` describes the file; the other result is a diagnostic."""
    report: Dict[str, Any] = {"as_served": verify_signature(original, trust), "revocation_checked": False}
    header = original[:1029].find(b"%PDF-")
    if header > 0 and not original[:header].strip():
        report["diagnostic_without_leading_whitespace"] = verify_signature(original[header:], trust)
    return report
