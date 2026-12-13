"""Preload in the forkserver before accepting requests and before child sys.path resets."""

import engine
import server  # noqa: F401  register the MCP tools in the clean forkserver

engine.load_engine(False)
engine.client_skills()
