"""Reachy Sensei: the family tutor modes added to the conversation app.

Everything specific to the tutor lives in this package, so that the patches to Pollen's files stay short and merges
from upstream stay easy (every patch is marked with a ``reachy-sensei:`` comment).

- ``settings``: where the ``sensei-dojo`` server is (``SENSEI_DOJO_URL``, else found on the network by mDNS).
- ``client``: thin async HTTP client to ``sensei-dojo``.
- ``context``: who Reachy is talking to and in which mode (child, lesson, tutor session), plus the prompt parts
  derived from it.
- ``modes``: registry of the modes (``normal``, ``tutor``...) and the deferred mode switch.
- ``events``: background task listening to the server's SSE stream (requests sent from the phone).
"""
