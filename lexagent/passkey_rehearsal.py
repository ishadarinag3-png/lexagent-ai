"""Offline WebAuthn rehearsal only. No HTTP routes, persistence or session issuance."""
from secrets import token_bytes
from time import monotonic

from webauthn import verify_authentication_response, verify_registration_response

RP_ID = "owner.example.test"
ORIGIN = "https://" + RP_ID


class Ceremony:
    """Single-threaded test harness. Each challenge permits just one attempt."""

    def __init__(self):
        self.challenge = token_bytes(32)
        self.deadline = monotonic() + 120

    def _consume(self):
        challenge, self.challenge = self.challenge, None
        if not challenge or monotonic() >= self.deadline:
            raise ValueError("Expired or consumed challenge")
        return dict(expected_challenge=challenge, expected_origin=ORIGIN,
                    expected_rp_id=RP_ID, require_user_verification=True)

    def register(self, credential):
        return verify_registration_response(credential=credential, **self._consume())

    def authenticate(self, credential, registration):
        result = verify_authentication_response(
            credential=credential, credential_public_key=registration.credential_public_key,
            credential_current_sign_count=registration.sign_count, **self._consume())
        if result.credential_id != registration.credential_id:
            raise ValueError("Unregistered credential")
        return result
