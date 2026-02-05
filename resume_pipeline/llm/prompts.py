"""
Load prompts from user-specific file (gitignored) or fall back to example prompts.

- Set PROMPTS_FILE to the path of a .py file to use your prompts (can be outside the repo).
- Or create prompts_user.py in this directory (copy from prompts_example.py and edit);
  it is gitignored so your custom prompts are not committed.
- If neither exists, prompts_example.py (generic, less specific) is used.

All symbols (EXTRACTION_SYSTEM, diff_user, etc.) are re-exported from the chosen module.
"""

import importlib.util
import os
import sys
from pathlib import Path

# Names that must exist in any prompts module (for validation)
_REQUIRED = {
    "EXTRACTION_SYSTEM",
    "extraction_user",
    "DIFF_SYSTEM",
    "diff_user",
    "SHORTEN_SYSTEM",
    "shorten_user",
    "KEYWORD_HIGHLIGHT_SYSTEM",
    "keyword_highlight_user",
    "SUMMARY_DIFF_SYSTEM",
    "summary_diff_user",
    "VALIDATION_SYSTEM",
    "validation_user",
}


def _load_module_from_path(name: str, path: str | Path):
    """Load a Python module from a file path. Returns the module or None on error."""
    path = Path(path).resolve()
    if not path.is_file() or path.suffix != ".py":
        return None
    try:
        spec = importlib.util.spec_from_file_location(name, path)
        if spec is None or spec.loader is None:
            return None
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
        return mod
    except Exception:
        return None


def _get_prompts_module():
    # 1) PROMPTS_FILE env (path to .py file)
    env_path = os.environ.get("PROMPTS_FILE")
    if env_path:
        mod = _load_module_from_path("resume_pipeline.llm.prompts_user", env_path)
        if mod is not None and _REQUIRED.issubset(dir(mod)):
            return mod

    # 2) prompts_user.py in this directory (gitignored)
    this_dir = Path(__file__).resolve().parent
    user_file = this_dir / "prompts_user.py"
    if user_file.is_file():
        mod = _load_module_from_path("resume_pipeline.llm.prompts_user", user_file)
        if mod is not None and _REQUIRED.issubset(dir(mod)):
            return mod

    # 3) Fallback: example prompts (shipped with repo)
    from resume_pipeline.llm import prompts_example

    return prompts_example


_prompts = _get_prompts_module()

# Re-export everything public from the chosen module
for _name in dir(_prompts):
    if not _name.startswith("_"):
        globals()[_name] = getattr(_prompts, _name)

__all__ = sorted(_REQUIRED)
