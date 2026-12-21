# Optional visual assets

The share-card renderer works fully offline with a procedural particle field. It also accepts optional generated backgrounds at these paths:

- `agent_wrapped_background_aurora.png`
- `agent_wrapped_background_cyber.png`
- `agent_wrapped_background_nebula.png`

Place them in this folder. Each image is composited under the local particle, grid, orbit, chart, and typography layers. The renderer never fetches an image over the network.
