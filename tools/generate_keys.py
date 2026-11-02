#!/usr/bin/env python3
"""
===============================================================================
 generate_keys.py: create the signing keypair (run once)
===============================================================================

 WHAT THIS DOES
 Generates an Ed25519 keypair and prints both halves as base64. Nothing is
 written to disk.

   PRIVATE key -> GitHub repository secret UNTRACK_SIGNING_KEY, plus a copy in
                  a password manager. Never committed.
   PUBLIC key  -> content/pubkey.txt (committed) and the PUBLIC_KEY constant
                  in the app's BundledContent.kt.

 ROTATION
 A new pair invalidates the old one: apps carrying the old public key reject
 anything signed with the new private key until they update. To rotate:
 generate a new pair, replace the UNTRACK_SIGNING_KEY secret, commit the new
 content/pubkey.txt, and release an app update with the new public key.
===============================================================================
"""

import base64
import sys

try:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
except ImportError:
    print("Missing dependency. Run: pip install -r tools/requirements.txt")
    sys.exit(2)


def to_base64(key_bytes):
    """Raw key bytes as base64 text."""
    return base64.b64encode(key_bytes).decode()


def main():
    private_key = Ed25519PrivateKey.generate()
    public_key = private_key.public_key()

    private_bytes = private_key.private_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PrivateFormat.Raw,
        encryption_algorithm=serialization.NoEncryption(),
    )
    public_bytes = public_key.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )

    print("Ed25519 keypair generated.\n")
    print("PRIVATE KEY  (secret; save as GitHub secret UNTRACK_SIGNING_KEY, never commit):")
    print("  " + to_base64(private_bytes) + "\n")
    print("PUBLIC KEY   (safe to publish; save to content/pubkey.txt and embed in the app):")
    print("  " + to_base64(public_bytes))


if __name__ == "__main__":
    main()
