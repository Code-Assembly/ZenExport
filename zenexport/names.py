"""File, project and revision names."""

import re

_REVISION = re.compile(r"v(\d+)(?:[ _-].*)?", re.IGNORECASE)
_DEVICE = re.compile(r"(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", re.IGNORECASE)


def sanitize_filename(name, fallback="Unnamed"):
    name = re.sub(r"\(Untitled\)", "", str(name), flags=re.IGNORECASE)
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip().rstrip(". ")
    name = name[:100].rstrip(". ") or fallback
    return "_" + name if _DEVICE.fullmatch(name) else name


def design_display_name(name):
    return sanitize_filename(re.sub(r"[\s_]v\d+$", "", name, flags=re.IGNORECASE))


def revision_number(folder_name):
    """The number of a revision folder such as v05_wider-base, or None for any other name."""
    match = _REVISION.fullmatch(folder_name)
    return int(match.group(1)) if match else None


def revision_label(number):
    return f"v{number:02d}"


def revision_folder_name(number, description=""):
    # Spaces need quoting in shells and escaping in links; the full note stays in the manifest.
    description = re.sub(r"\s+", "-", sanitize_filename(description, fallback=""))[:60].rstrip(". _-")
    return f"{revision_label(number)}_{description}" if description else revision_label(number)


class NameAllocator:
    """Keep distinct objects distinct even on case-insensitive filesystems."""

    def __init__(self):
        self.used = set()

    def allocate(self, name):
        base = candidate = sanitize_filename(name)
        number = 2
        while candidate.casefold() in self.used:
            candidate = f"{base}__{number}"
            number += 1
        self.used.add(candidate.casefold())
        return candidate
