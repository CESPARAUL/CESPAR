"""Profile pictures, stored in the database (see UserAvatar)."""
import io

from django.db import DatabaseError, transaction
from django.urls import reverse
from PIL import Image, ImageOps

AVATAR_SIZE = 400  # px, square


def save_avatar(user, upload):
    """Turn an uploaded image into a square JPEG and store it for `user`.
    Phone photos are rotated by their EXIF tag first, so they don't show
    sideways."""
    from apps.accounts.models import UserAvatar

    image = ImageOps.exif_transpose(Image.open(upload))
    if image.mode not in ("RGB", "L"):
        background = Image.new("RGB", image.size, (255, 255, 255))
        image = image.convert("RGBA")
        background.paste(image, mask=image.split()[-1])
        image = background
    image = ImageOps.fit(image.convert("RGB"), (AVATAR_SIZE, AVATAR_SIZE), Image.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=85, optimize=True)

    avatar, created = UserAvatar.objects.get_or_create(
        user=user, defaults={"data": buffer.getvalue()}
    )
    if not created:
        avatar.data = buffer.getvalue()
        avatar.version += 1
        avatar.save(update_fields=["data", "version", "updated_at"])
    return avatar


def avatar_url(user, request=None):
    """Absolute URL of the user's picture, or None. Never raises, so a
    missing table (migration not yet applied) can't break login or /me."""
    from apps.accounts.models import UserAvatar

    try:
        with transaction.atomic():
            version = (
                UserAvatar.objects.filter(user=user).values_list("version", flat=True).first()
            )
    except DatabaseError:
        return None
    if version is None:
        return None
    url = f"{reverse('auth-avatar', kwargs={'user_id': user.pk})}?v={version}"
    return request.build_absolute_uri(url) if request else url
