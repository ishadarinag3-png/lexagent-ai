"""Synthetic authenticator with an ephemeral key and no external services."""
import base64
import hashlib
import json
import secrets

import pytest

pytest.importorskip("webauthn")
import cbor2
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from webauthn.helpers.exceptions import InvalidAuthenticationResponse
from lexagent.passkey_rehearsal import Ceremony, ORIGIN, RP_ID
from lexagent.passkey_store import Passkey, PasskeyStore


def encode(data):
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def test_registration_and_assertion(tmp_db):
    key = ec.generate_private_key(ec.SECP256R1())
    point = key.public_key().public_numbers()
    public = cbor2.dumps({1: 2, 3: -7, -1: 1, -2: point.x.to_bytes(32), -3: point.y.to_bytes(32)})
    cid = secrets.token_bytes(32)
    credential = dict(id=encode(cid), rawId=encode(cid), type="public-key")
    rp_hash = hashlib.sha256(RP_ID.encode()).digest()
    reg = Ceremony()
    client = json.dumps(dict(type="webauthn.create", challenge=encode(reg.challenge), origin=ORIGIN)).encode()
    data = rp_hash + bytes([0x45]) + bytes(20) + len(cid).to_bytes(2) + cid + public
    attestation = cbor2.dumps(dict(fmt="none", attStmt={}, authData=data))
    registered = reg.register(dict(**credential, response=dict(clientDataJSON=encode(client),
                                                              attestationObject=encode(attestation))))
    assert registered.user_verified
    store = PasskeyStore(tmp_db, owner="owner@example.test", rp_id=RP_ID)
    public_credential = Passkey(registered.credential_id, registered.credential_public_key, registered.sign_count)
    store.enroll_verified(public_credential)
    assert store.get_active(cid) == public_credential
    for origin, flags in [(ORIGIN, 5), (ORIGIN, 1), ("https://other.example.test", 5)]:
        auth = Ceremony()
        client = json.dumps(dict(type="webauthn.get", challenge=encode(auth.challenge), origin=origin)).encode()
        data = rp_hash + bytes([flags]) + (1).to_bytes(4)
        sig = key.sign(data + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256()))
        assertion = dict(**credential, response=dict(clientDataJSON=encode(client),
                         authenticatorData=encode(data), signature=encode(sig)))
        if origin == ORIGIN and flags == 5:
            verified = auth.authenticate(assertion, registered)
            assert verified.user_verified
            assert store.record_verified_assertion(public_credential, verified.new_sign_count)
            assert not store.record_verified_assertion(public_credential, verified.new_sign_count)
        else:
            with pytest.raises(InvalidAuthenticationResponse):
                auth.authenticate(assertion, registered)
        with pytest.raises(ValueError, match="consumed"):
            auth.authenticate(assertion, registered)
    expired = Ceremony()
    expired.deadline = 0
    with pytest.raises(ValueError, match="Expired"):
        expired.authenticate(assertion, registered)
