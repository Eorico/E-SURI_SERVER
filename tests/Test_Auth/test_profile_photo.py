"""Uploading, replacing and removing a profile photo.

The "Change photo" button used to be wired to nothing at all - no endpoint, no
field on the profile. These cover the parts worth getting wrong: that a photo
is stored square and small rather than at camera-roll size, that replacing one
does not leave the old bytes behind, and that something which is not an image
is refused however it is labelled.
"""

from __future__ import annotations

import uuid

import pytest

from api.shared.domain.errors import ValidationError
from api.shared.infrastructure.config import settings
from api.shared.infrastructure.storage import (
    InMemoryObjectStore,
    StorageService,
    square_avatar,
    validate_avatar,
)


def jpeg(width: int, height: int) -> bytes:
    """A real JPEG, so the magic-byte check sees what it is meant to see."""
    cv2 = pytest.importorskip("cv2")
    numpy = pytest.importorskip("numpy")
    image = numpy.full((height, width, 3), 128, dtype=numpy.uint8)
    ok, encoded = cv2.imencode(".jpg", image)
    assert ok
    return encoded.tobytes()


@pytest.fixture
def storage() -> StorageService:
    return StorageService(InMemoryObjectStore())


# --------------------------------------------------------------------------- #
# What is accepted                                                             #
# --------------------------------------------------------------------------- #
def test_a_real_jpeg_is_accepted():
    assert validate_avatar(jpeg(64, 64), "image/jpeg") == "image/jpeg"


def test_an_empty_file_is_refused():
    with pytest.raises(ValidationError):
        validate_avatar(b"", "image/jpeg")


def test_something_that_is_not_an_image_is_refused():
    """Including when it claims to be one - the bytes decide, not the header."""
    with pytest.raises(ValidationError):
        validate_avatar(b"<html>not a photo</html>", "image/jpeg")


def test_a_photo_over_the_limit_is_refused():
    with pytest.raises(ValidationError):
        validate_avatar(b"\xff\xd8\xff" + b"0" * settings.MAX_AVATAR_BYTES, "image/jpeg")


# --------------------------------------------------------------------------- #
# What is stored                                                               #
# --------------------------------------------------------------------------- #
def test_a_wide_photo_is_cropped_square():
    cv2 = pytest.importorskip("cv2")
    numpy = pytest.importorskip("numpy")

    stored, content_type = square_avatar(jpeg(800, 400))

    decoded = cv2.imdecode(numpy.frombuffer(stored, dtype=numpy.uint8), cv2.IMREAD_COLOR)
    assert decoded.shape[0] == decoded.shape[1] == settings.AVATAR_EDGE_PX
    assert content_type == "image/jpeg"


def test_the_stored_photo_is_far_smaller_than_the_original():
    """A 2000px portrait shown in an 80px circle should not cost 2000px."""
    original = jpeg(2000, 2000)
    stored, _ = square_avatar(original)

    assert len(stored) < len(original)


def test_an_unreadable_file_is_stored_as_it_arrived():
    """A photo that will not shrink is still the photo they chose."""
    data = b"\xff\xd8\xff" + b"not really a jpeg"

    stored, content_type = square_avatar(data)

    assert stored == data
    assert content_type == ""


# --------------------------------------------------------------------------- #
# Replacing and removing                                                       #
# --------------------------------------------------------------------------- #
def test_replacing_a_photo_overwrites_rather_than_accumulates(storage):
    user_id = uuid.uuid4()

    storage.upload_avatar(user_id=user_id, data=jpeg(200, 200), content_type="image/jpeg")
    storage.upload_avatar(user_id=user_id, data=jpeg(300, 300), content_type="image/jpeg")

    held = [key for key in storage.store.files if key[0] == settings.AVATAR_BUCKET]
    assert len(held) == 1


def test_the_path_is_the_user_id_so_nothing_in_the_request_picks_it(storage):
    user_id = uuid.uuid4()

    path = storage.upload_avatar(user_id=user_id, data=jpeg(64, 64), content_type="image/jpeg")

    assert path == f"{user_id}.jpg"


def test_removing_a_photo_deletes_the_bytes(storage):
    user_id = uuid.uuid4()
    storage.upload_avatar(user_id=user_id, data=jpeg(64, 64), content_type="image/jpeg")

    storage.delete_avatar(user_id=user_id)

    assert not [key for key in storage.store.files if key[0] == settings.AVATAR_BUCKET]


def test_removing_a_photo_that_is_not_there_is_not_an_error(storage):
    storage.delete_avatar(user_id=uuid.uuid4())
