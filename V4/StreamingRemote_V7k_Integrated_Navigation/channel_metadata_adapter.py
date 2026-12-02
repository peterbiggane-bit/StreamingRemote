import json
import re
from pathlib import Path


def normalize_channel(name):
    return re.sub(r"[^a-z0-9]", "", str(name).casefold())


class ChannelMetadataAdapter:
    """Exact-match local logo resolver with optional licensed manifest."""

    SUPPORTED = {".png", ".jpg", ".jpeg", ".webp"}

    def __init__(self, artwork_dir, manifest_path=None):
        self.artwork_dir = Path(artwork_dir)
        self.manifest_path = Path(manifest_path) if manifest_path else None
        self.manifest = {}
        self.reload_manifest()

    def reload_manifest(self):
        if not self.manifest_path or not self.manifest_path.is_file():
            self.manifest = {}
            return 0

        with self.manifest_path.open("r", encoding="utf-8-sig") as handle:
            data = json.load(handle)

        if not isinstance(data, dict):
            raise ValueError("Metadata manifest must be a JSON object")

        self.manifest = data
        return len(data)

    def logo_path(self, channel_name):
        name = str(channel_name)
        target = normalize_channel(name)

        if not target:
            return None

        record = self.manifest.get(name)

        if isinstance(record, dict):
            filename = record.get("logo_file")

            if isinstance(filename, str) and filename:
                candidate = self.artwork_dir / filename

                if (
                    candidate.is_file()
                    and candidate.suffix.lower() in self.SUPPORTED
                    and candidate.resolve().parent == self.artwork_dir.resolve()
                ):
                    return candidate

        if not self.artwork_dir.is_dir():
            return None

        for candidate in sorted(self.artwork_dir.iterdir()):
            if (
                candidate.is_file()
                and candidate.suffix.lower() in self.SUPPORTED
                and normalize_channel(candidate.stem) == target
            ):
                return candidate

        return None
