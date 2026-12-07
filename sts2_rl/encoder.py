"""PLAN: Turn a `state` message into model inputs.

- Card/enemy/status id vocabularies and feature vectors (fixed-size, padded).
- Build the action list and action mask from legal_actions.
- Map a chosen action index back to an `action` message.
"""
