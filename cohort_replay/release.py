"""Release policy shared by all aggregate endpoints and the CLI."""

MINIMUM_RELEASE = 10


def release_count(count):
    if count < MINIMUM_RELEASE:
        return {"status": "suppressed", "minimum_release": MINIMUM_RELEASE}
    return {"status": "released", "count": count, "minimum_release": MINIMUM_RELEASE}
