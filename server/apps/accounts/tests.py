import io

from django.test import TestCase
from PIL import Image
from rest_framework.test import APIClient

from apps.accounts.models import User, UserAvatar


def image_file(size=(800, 400), color=(200, 30, 30)):
    buffer = io.BytesIO()
    Image.new("RGBA", size, color + (255,)).save(buffer, format="PNG")
    buffer.seek(0)
    buffer.name = "photo.png"
    return buffer


class AvatarTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="r@example.com", password="Passw0rd!x", name="Ada Lovelace", email_verified=True
        )
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def upload(self, f):
        return self.client.patch("/api/auth/me", {"avatar": f}, format="multipart")

    def test_upload_is_stored_in_db_and_served(self):
        response = self.upload(image_file())
        self.assertEqual(response.status_code, 200)
        url = response.json()["user"]["avatar"]
        self.assertIn(f"/api/auth/avatar/{self.user.pk}?v=1", url)

        served = APIClient().get(url.split("testserver")[1])  # no login needed
        self.assertEqual(served.status_code, 200)
        self.assertEqual(served["Content-Type"], "image/jpeg")
        self.assertIn("immutable", served["Cache-Control"])
        self.assertEqual(Image.open(io.BytesIO(served.content)).size, (400, 400))

    def test_replacing_bumps_version(self):
        self.upload(image_file())
        url = self.upload(image_file(color=(0, 0, 255))).json()["user"]["avatar"]
        self.assertTrue(url.endswith("?v=2"))
        self.assertEqual(UserAvatar.objects.count(), 1)

    def test_sideways_phone_photo_is_rotated_upright(self):
        # Stored pixels: red top half, blue bottom half, tagged EXIF 6
        # ("rotate 90 clockwise to view"). Upright, red should be on the right.
        raw = Image.new("RGB", (400, 400), (255, 0, 0))
        raw.paste((0, 0, 255), (0, 200, 400, 400))
        exif = Image.Exif()
        exif[0x0112] = 6
        buffer = io.BytesIO()
        raw.save(buffer, format="JPEG", exif=exif)
        buffer.seek(0)
        buffer.name = "phone.jpg"
        self.upload(buffer)
        stored = Image.open(io.BytesIO(bytes(UserAvatar.objects.get(user=self.user).data)))
        right, left = stored.getpixel((350, 200)), stored.getpixel((50, 200))
        self.assertGreater(right[0], 200)  # red on the right
        self.assertGreater(left[2], 200)  # blue on the left

    def test_non_image_rejected(self):
        bad = io.BytesIO(b"not an image")
        bad.name = "x.png"
        self.assertEqual(self.upload(bad).status_code, 400)
        self.assertFalse(UserAvatar.objects.exists())

    def test_no_avatar_is_null_and_404(self):
        self.assertIsNone(self.client.get("/api/auth/me").json()["user"]["avatar"])
        self.assertEqual(APIClient().get(f"/api/auth/avatar/{self.user.pk}").status_code, 404)

    def test_https_behind_render_proxy(self):
        self.upload(image_file())
        response = self.client.get("/api/auth/me", HTTP_X_FORWARDED_PROTO="https")
        self.assertTrue(response.json()["user"]["avatar"].startswith("https://"))

    def test_name_only_update_keeps_avatar(self):
        self.upload(image_file())
        response = self.client.patch("/api/auth/me", {"name": "Ada L"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(response.json()["user"]["avatar"])
