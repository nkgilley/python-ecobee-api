"""Utility functions for the python-ecobee-api library."""
import os
from typing import Any

try:
    import simplejson as json  # type: ignore[import-untyped]
except ImportError:
    import json

from .const import _LOGGER


def config_from_file(
    filename: str, config: dict[str, Any] | None = None
) -> dict[str, Any] | bool:
    """Reads/writes json from/to a filename."""
    if config:
        # We're writing configuration
        try:
            with open(filename, "w") as fdesc:
                fdesc.write(json.dumps(config))
                return True
        except IOError as error:
            _LOGGER.exception(error)
            return False
    else:
        # We're reading config
        if os.path.isfile(filename):
            try:
                with open(filename, "r") as fdesc:
                    data: dict[str, Any] = json.loads(fdesc.read())
                    return data
            except IOError as error:
                _LOGGER.exception(error)
                return False
        else:
            return {}


def convert_to_bool(input: Any) -> bool:
    """Convert a config value to boolean."""
    return str(input).lower() in ["true", "1", "t", "y", "yes"]
