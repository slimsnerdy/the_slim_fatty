from datetime import datetime, timezone
import io
import json
import tempfile
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from blog.models import Post, PostImage
from blog.services.caption import generate_caption
from blog.services.gemini import generate_text
from blog.services.post_ai import (
    _fetch_random_voice_examples,
    generate_post_fields,
    get_voice_system_instruction,
)

User = get_user_model()


def _make_test_image(name="test.png", size=(400, 300), color=(220, 120, 80)):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/png")


class GalleryManagerTests(TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self._media_override = override_settings(
            MEDIA_ROOT=self._tmpdir.name,
            STORAGES={
                "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
                "staticfiles": {
                    "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
                },
            },
        )
        self._media_override.enable()
        self.addCleanup(self._media_override.disable)
        self.addCleanup(self._tmpdir.cleanup)

        self.staff_user = User.objects.create_superuser(
            username="nicole",
            email="nicole@example.com",
            password="test-password-123",
        )
        self.post = Post.objects.create(
            title="Garlic Butter Sourdough",
            slug="garlic-butter-sourdough",
            author=self.staff_user,
            intro="<p>Warm and crusty sourdough.</p>",
            recipe="<p>Flour, water, salt, garlic butter.</p>",
            meta_description="Crusty garlic butter sourdough bread recipe.",
            status=1,
            image=_make_test_image("hero.png", size=(800, 600)),
        )

    def test_post_detail_respects_postimage_order_for_pair_chunking(self):
        img_a = PostImage.objects.create(
            post=self.post,
            image=_make_test_image("a.png", size=(800, 600)),
            image_alt="Photo A",
            order=3,
        )
        img_b = PostImage.objects.create(
            post=self.post,
            image=_make_test_image("b.png", size=(800, 600)),
            image_alt="Photo B",
            order=1,
        )
        img_c = PostImage.objects.create(
            post=self.post,
            image=_make_test_image("c.png", size=(800, 600)),
            image_alt="Photo C",
            order=2,
        )

        response = self.client.get(reverse("post_detail", args=[self.post.slug]))
        self.assertEqual(response.status_code, 200)

        ordered_ids = [img.pk for img in response.context["image_list"]]
        self.assertEqual(ordered_ids, [img_b.pk, img_c.pk, img_a.pk])

        gallery_rows = response.context["gallery_rows"]
        self.assertEqual(len(gallery_rows), 2)
        self.assertEqual([it["obj"].pk for it in gallery_rows[0]["items"]], [img_b.pk, img_c.pk])
        self.assertEqual([it["obj"].pk for it in gallery_rows[1]["items"]], [img_a.pk])

    def test_admin_bulk_multi_image_upload_appends_in_order(self):
        existing = PostImage.objects.create(
            post=self.post,
            image=_make_test_image("existing.png"),
            order=1,
        )
        self.client.force_login(self.staff_user)

        change_url = reverse("admin:blog_post_change", args=[self.post.pk])
        get_resp = self.client.get(change_url)
        self.assertEqual(get_resp.status_code, 200)
        self.assertContains(get_resp, "tsf-bulk-dropzone")
        self.assertContains(get_resp, "tsf-generate-ai-btn")

        post_data = {
            "title": self.post.title,
            "slug": self.post.slug,
            "category": self.post.category,
            "author": self.staff_user.pk,
            "intro": self.post.intro,
            "recipe": self.post.recipe,
            "meta_description": self.post.meta_description,
            "status": self.post.status,
            "image_alt": "Crusty sourdough loaf",
            "postimage_set-TOTAL_FORMS": "1",
            "postimage_set-INITIAL_FORMS": "1",
            "postimage_set-MIN_NUM_FORMS": "0",
            "postimage_set-MAX_NUM_FORMS": "1000",
            "postimage_set-0-id": str(existing.pk),
            "postimage_set-0-post": str(self.post.pk),
            "postimage_set-0-image_alt": "Existing photo",
            "postimage_set-0-order": "1",
            "bulk_gallery_images": [
                _make_test_image("bulk_1.png"),
                _make_test_image("bulk_2.png"),
            ],
            "_continue": "Save and continue editing",
        }
        post_resp = self.client.post(change_url, post_data)
        self.assertEqual(post_resp.status_code, 302)

        gallery = list(PostImage.objects.filter(post=self.post).order_by("order", "id"))
        self.assertEqual(len(gallery), 3)
        self.assertEqual([g.order for g in gallery], [1, 2, 3])
        self.assertIn("bulk_1", gallery[1].image.name)
        self.assertIn("bulk_2", gallery[2].image.name)

    def test_cover_image_widget_inline_no_clear_and_delete_on_save(self):
        existing = PostImage.objects.create(
            post=self.post,
            image=_make_test_image("keep_me.png"),
            image_alt="Keep me",
            order=1,
        )
        self.client.force_login(self.staff_user)
        change_url = reverse("admin:blog_post_change", args=[self.post.pk])

        # 1. GET renders Cover Image / Cover Image Alt labels, help text, 110px cover thumbnail widget, wide textareas, and no Clear checkbox on inline
        get_resp = self.client.get(change_url)
        self.assertEqual(get_resp.status_code, 200)
        self.assertContains(get_resp, "Cover Image")
        self.assertContains(get_resp, "Cover Image Alt")
        self.assertContains(
            get_resp,
            "Required. Main photo shown on recipe cards and at the top of the post.",
        )
        self.assertContains(get_resp, "tsf-cover-image-widget")
        self.assertContains(get_resp, "tsf-wide-meta-input")
        self.assertContains(get_resp, "width: 110px; height: 110px;")
        self.assertContains(get_resp, "data-full-src=")
        self.assertContains(get_resp, "Gallery")
        self.assertContains(get_resp, "tsf-file-btn")
        self.assertContains(get_resp, ">Replace</label>")
        self.assertNotContains(get_resp, "postimage_set-0-image-clear")

        # Verify field order: image & image_alt appear after author and before intro & recipe
        html_body = get_resp.content.decode("utf-8")
        self.assertLess(html_body.index('name="author"'), html_body.index('name="image"'))
        self.assertLess(html_body.index('name="image"'), html_body.index('name="image_alt"'))
        self.assertLess(html_body.index('name="image_alt"'), html_body.index('name="intro"'))
        self.assertLess(html_body.index('name="intro"'), html_body.index('name="recipe"'))

        # 2. Saving without re-uploading preserves both Post.image (Cover Image) and PostImage.image
        base_data = {
            "title": self.post.title,
            "slug": self.post.slug,
            "category": self.post.category,
            "author": self.staff_user.pk,
            "intro": self.post.intro,
            "recipe": self.post.recipe,
            "meta_description": self.post.meta_description,
            "status": self.post.status,
            "image_alt": "Cover alt",
            "postimage_set-TOTAL_FORMS": "1",
            "postimage_set-INITIAL_FORMS": "1",
            "postimage_set-MIN_NUM_FORMS": "0",
            "postimage_set-MAX_NUM_FORMS": "1000",
            "postimage_set-0-id": str(existing.pk),
            "postimage_set-0-post": str(self.post.pk),
            "postimage_set-0-image_alt": "Updated alt",
            "postimage_set-0-order": "1",
            "_continue": "Save and continue editing",
        }
        save_resp = self.client.post(change_url, base_data)
        self.assertEqual(save_resp.status_code, 302)
        self.post.refresh_from_db()
        existing.refresh_from_db()
        self.assertIn("hero", self.post.image.name)
        self.assertIn("keep_me", existing.image.name)
        self.assertEqual(existing.image_alt, "Updated alt")

        # 3. Marking DELETE and saving removes the PostImage row
        delete_data = dict(base_data)
        delete_data["postimage_set-0-DELETE"] = "on"
        del_resp = self.client.post(change_url, delete_data)
        self.assertEqual(del_resp.status_code, 302)
        self.assertFalse(PostImage.objects.filter(pk=existing.pk).exists())

    def test_admin_sidebar_ordering_and_post_changelist_columns(self):
        self.client.force_login(self.staff_user)

        # Bare /admin/ redirects directly to Posts changelist
        index_resp = self.client.get(reverse("admin:index"))
        self.assertRedirects(index_resp, reverse("admin:blog_post_changelist"))

        # Posts changelist has Cover 2nd after Title, no Slug column, sharp-corner lightbox attr,
        # and sidebar shows only blog (Posts, Tags) and accounts (Users)
        changelist_resp = self.client.get(reverse("admin:blog_post_changelist"))
        self.assertEqual(changelist_resp.status_code, 200)
        app_list = changelist_resp.context["available_apps"]
        app_labels = [a["app_label"] for a in app_list]
        self.assertEqual(app_labels[0], "blog")
        self.assertNotIn("auth", app_labels)
        self.assertNotIn("sites", app_labels)
        blog_models = [m["object_name"] for m in app_list[0]["models"]]
        self.assertEqual(blog_models, ["Post", "Tag"])
        accounts_app = next(a for a in app_list if a["app_label"] == "accounts")
        self.assertEqual([m["object_name"] for m in accounts_app["models"]], ["CustomUser"])

        html_body = changelist_resp.content.decode("utf-8")
        self.assertNotIn("column-slug", html_body)
        self.assertLess(html_body.index("column-title"), html_body.index("column-image_preview"))
        self.assertContains(changelist_resp, "Cover")
        self.assertContains(changelist_resp, "border-radius: 0;")
        self.assertContains(changelist_resp, "data-full-src=")

        # View on site uses relative get_absolute_url() rather than example.com
        change_resp = self.client.get(reverse("admin:blog_post_change", args=[self.post.pk]))
        self.assertContains(change_resp, f'href="{self.post.get_absolute_url()}"')
        self.assertNotContains(change_resp, "example.com")

        # Public /accounts/ auth routes are removed (404) so login/reset cannot bypass /CATS/
        self.assertEqual(self.client.get("/accounts/login/").status_code, 404)
        self.assertEqual(self.client.get("/accounts/password_reset/").status_code, 404)

        # Direct delete_selected with post=yes deletes immediately and redirects back to changelist
        doomed = Post.objects.create(
            title="Temporary Draft To Delete",
            slug="temporary-draft-to-delete",
            author=self.staff_user,
            meta_description="Temp post.",
            status=0,
            image=_make_test_image("temp.png"),
        )
        del_resp = self.client.post(
            reverse("admin:blog_post_changelist"),
            {
                "action": "delete_selected",
                "select_across": "0",
                "index": "0",
                "_selected_action": [str(doomed.pk)],
                "post": "yes",
            },
        )
        self.assertEqual(del_resp.status_code, 302)
        self.assertFalse(Post.objects.filter(pk=doomed.pk).exists())

    def test_related_popup_iframe_headers_and_bridge(self):
        self.client.force_login(self.staff_user)

        # Admin page loads related_popup_modal.js and sends X-Frame-Options: SAMEORIGIN
        change_resp = self.client.get(reverse("admin:blog_post_change", args=[self.post.pk]))
        self.assertEqual(change_resp.status_code, 200)
        self.assertEqual(change_resp.headers.get("X-Frame-Options"), "SAMEORIGIN")
        self.assertContains(change_resp, "admin/js/related_popup_modal.js")

        # Submitting a Tag add form with _popup=1 renders popup_response.html with iframe opener bridge
        add_tag_url = reverse("admin:blog_tag_add") + "?_popup=1"
        popup_resp = self.client.post(
            add_tag_url,
            {"name": "Air Fryer", "slug": "air-fryer", "_popup": "1"},
        )
        self.assertEqual(popup_resp.status_code, 200)
        self.assertContains(popup_resp, "window.opener = window.parent")
        self.assertContains(popup_resp, "popup_response.js")


class GeminiAndAdminAiTests(TestCase):
    def setUp(self):
        self.staff_user = User.objects.create_superuser(
            username="admin_nicole",
            email="admin_nicole@example.com",
            password="test-password-123",
        )
        self.regular_user = User.objects.create_user(
            username="reader",
            email="reader@example.com",
            password="test-password-123",
        )
        self.sample_post = Post.objects.create(
            title="Matcha Mochi Brownies",
            slug="matcha-mochi-brownies",
            author=self.staff_user,
            intro="<p>Chewy, fudgy, and bursting with earthy matcha flavor!</p>",
            recipe="<p>Sweet rice flour, matcha powder, butter, eggs, sugar.</p>",
            meta_description="Chewy matcha mochi brownies made from scratch.",
            status=1,
        )

    @patch("blog.services.gemini.time.sleep")
    @patch("blog.services.gemini.genai.Client")
    def test_centralized_gemini_failover_chain(self, mock_client_cls, mock_sleep):
        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client

        ok_resp = MagicMock()
        ok_resp.text = "Success from backup model"
        mock_client.models.generate_content.side_effect = [
            RuntimeError("quota"),
            ok_resp,
        ]

        with patch.dict("os.environ", {"GEMINI_API_KEY": "fake-key"}):
            text, model_used = generate_text("Say hi", fast_failover=True)

        self.assertEqual(text, "Success from backup model")
        self.assertEqual(model_used, "gemini-3.5-flash-lite")
        mock_sleep.assert_called_once_with(1)

    @patch("blog.services.caption.generate_text")
    def test_caption_service_reuses_centralized_gemini(self, mock_generate_text):
        mock_generate_text.return_value = (
            "Crispy golden perfection! 🍞 This sourdough is a weekend staple.\n\n"
            "Full recipe is up on the blog — link in bio! 🍩\n"
            "#Sourdough #HomemadeBread #TheSlimFatty",
            "gemini-3.5-flash-lite",
        )
        caption = generate_caption(title="Garlic Sourdough", description="<p>So good</p>")
        self.assertIn("Full recipe is up on the blog — link in bio! 🍩", caption)
        self.assertIn("#TheSlimFatty", caption)
        # Always enforces 5 hashtags
        hashtag_line = caption.splitlines()[-1]
        self.assertEqual(len(hashtag_line.split()), 5)

    @patch("blog.services.post_ai.generate_text")
    def test_generate_post_fields_sanitizes_and_clamps(self, mock_generate_text):
        long_meta = "A" * 200
        mock_generate_text.return_value = (
            json.dumps(
                {
                    "intro_html": "<p>Cozy <strong>spiced</strong> waffles!</p><script>alert(1)</script>",
                    "meta_description": long_meta,
                    "image_alt": "Golden stack of pumpkin waffles drizzled with maple syrup on a ceramic plate.",
                }
            ),
            "gemini-3.5-flash-lite",
        )

        result = generate_post_fields(
            title="Pumpkin Waffles",
            recipe_html="<p>Flour, pumpkin puree, cinnamon, eggs.</p>",
        )

        self.assertIn("<p>Cozy <strong>spiced</strong> waffles!</p>", result["intro_html"])
        self.assertNotIn("<script>", result["intro_html"])
        self.assertLessEqual(len(result["meta_description"]), 150)
        self.assertLessEqual(len(result["image_alt"]), 150)
        self.assertEqual(result["model"], "gemini-3.5-flash-lite")

    def test_generate_ai_endpoint_auth_and_validation(self):
        url = reverse("admin:blog_post_generate_ai")

        # Anonymous user redirected to admin login
        anon_resp = self.client.post(url, data="{}", content_type="application/json")
        self.assertEqual(anon_resp.status_code, 302)

        # Non-staff user rejected
        self.client.force_login(self.regular_user)
        non_staff_resp = self.client.post(url, data="{}", content_type="application/json")
        self.assertEqual(non_staff_resp.status_code, 302)

        # Staff user: GET -> 405
        self.client.force_login(self.staff_user)
        get_resp = self.client.get(url)
        self.assertEqual(get_resp.status_code, 405)

        # Staff user: empty title & recipe -> 400
        bad_resp = self.client.post(
            url,
            data=json.dumps({"title": "", "recipe_html": ""}),
            content_type="application/json",
        )
        self.assertEqual(bad_resp.status_code, 400)

    @patch("blog.services.post_ai.generate_text")
    def test_generate_ai_endpoint_success(self, mock_generate_text):
        mock_generate_text.return_value = (
            json.dumps(
                {
                    "intro_html": "<p>These crispy garlic knots disappear in minutes.</p>",
                    "meta_description": "Soft, buttery garlic knots brushed with fresh parsley and parmesan.",
                    "image_alt": "Warm golden garlic knots brushed with herb butter on a wooden board.",
                }
            ),
            "gemini-3.5-flash-lite",
        )

        self.client.force_login(self.staff_user)
        url = reverse("admin:blog_post_generate_ai")
        resp = self.client.post(
            url,
            data=json.dumps(
                {
                    "title": "Homemade Garlic Knots",
                    "recipe_html": "<p>Pizza dough, garlic, butter, parsley.</p>",
                    "category": "Breads & Pastries",
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["intro_html"], "<p>These crispy garlic knots disappear in minutes.</p>")
        self.assertLessEqual(len(data["meta_description"]), 150)
        self.assertLessEqual(len(data["image_alt"]), 150)
        self.assertEqual(data["model"], "gemini-3.5-flash-lite")

    @patch("blog.services.post_ai.generate_text")
    def test_regenerate_uses_higher_temp_and_anti_repeat_prompt(self, mock_generate_text):
        mock_generate_text.return_value = (
            json.dumps(
                {
                    "intro_html": "<p>A totally fresh take on garlic knots.</p>",
                    "meta_description": "Buttery garlic knots baked golden.",
                    "image_alt": "Golden garlic knots with herb butter.",
                }
            ),
            "gemini-3.5-flash-lite",
        )

        # 1. First click with rough manual notes -> polish notes at temperature=0.85
        generate_post_fields(
            title="Garlic Knots",
            recipe_html="<p>Dough, garlic, butter.</p>",
            existing_intro="<p>made these on sunday super easy</p>",
            regenerate=False,
        )
        first_prompt = mock_generate_text.call_args.args[0]
        self.assertIn("Rough manual notes from Nicole", first_prompt)
        self.assertEqual(mock_generate_text.call_args.kwargs["temperature"], 0.85)

        # 2. Second click (regenerate=True) -> fresh take at temperature=0.95
        generate_post_fields(
            title="Garlic Knots",
            recipe_html="<p>Dough, garlic, butter.</p>",
            existing_intro="<p>These crispy garlic knots disappear in minutes.</p>",
            regenerate=True,
        )
        second_prompt = mock_generate_text.call_args.args[0]
        self.assertIn("do NOT repeat", second_prompt)
        self.assertEqual(mock_generate_text.call_args.kwargs["temperature"], 0.95)
        self.assertEqual(
            mock_generate_text.call_args.kwargs["system_instruction"],
            get_voice_system_instruction(),
        )

    def test_random_voice_example_selector_filters_and_degrades_gracefully(self):
        long_intro = "<p>" + ("Warm, crisp, buttery home-baked goodness. " * 14) + "</p>"
        short_intro = "<p>Too short for a voice sample.</p>"

        # Create 6 qualifying pre-Dec-2026 published posts
        qualifying = []
        for idx in range(6):
            p = Post.objects.create(
                title=f"Qualifying Recipe {idx}",
                slug=f"qualifying-recipe-{idx}",
                author=self.staff_user,
                intro=long_intro,
                meta_description="Test meta.",
                status=1,
            )
            Post.objects.filter(pk=p.pk).update(
                created_on=datetime(2025, 6, idx + 1, tzinfo=timezone.utc)
            )
            qualifying.append(p)

        # Non-qualifying: short intro (pre-Dec-2026)
        short_post = Post.objects.create(
            title="Short Intro Post",
            slug="short-intro-post",
            author=self.staff_user,
            intro=short_intro,
            meta_description="Test meta.",
            status=1,
        )
        Post.objects.filter(pk=short_post.pk).update(
            created_on=datetime(2025, 5, 1, tzinfo=timezone.utc)
        )

        # Non-qualifying: Dec 2026 post (on/after cutoff)
        post_dec = Post.objects.create(
            title="December 2026 Post",
            slug="december-2026-post",
            author=self.staff_user,
            intro=long_intro,
            meta_description="Test meta.",
            status=1,
        )
        Post.objects.filter(pk=post_dec.pk).update(
            created_on=datetime(2026, 12, 2, tzinfo=timezone.utc)
        )

        # Non-qualifying: draft post (pre-Dec-2026)
        draft_post = Post.objects.create(
            title="Draft Pre-Dec Post",
            slug="draft-pre-dec-post",
            author=self.staff_user,
            intro=long_intro,
            meta_description="Test meta.",
            status=0,
        )
        Post.objects.filter(pk=draft_post.pk).update(
            created_on=datetime(2025, 4, 1, tzinfo=timezone.utc)
        )

        # Caps at 5, excludes excluded post, excludes short/draft/Dec-2026 posts
        excluded = qualifying[0]
        sampled = _fetch_random_voice_examples(exclude_post_id=excluded.pk, limit=5)
        self.assertEqual(len(sampled), 5)
        sampled_titles = {ex["title"] for ex in sampled}
        self.assertNotIn(excluded.title, sampled_titles)
        self.assertNotIn(short_post.title, sampled_titles)
        self.assertNotIn(post_dec.title, sampled_titles)
        self.assertNotIn(draft_post.title, sampled_titles)
        for ex in sampled:
            self.assertGreaterEqual(len(ex["intro_excerpt"]), 450)

        # Degrades gracefully when fewer than 5 qualifying posts exist
        Post.objects.filter(pk__in=[p.pk for p in qualifying[2:]]).delete()
        fewer = _fetch_random_voice_examples(limit=5)
        self.assertEqual(len(fewer), 2)

        # Voice system instruction loads from markdown and is cached
        voice_prompt = get_voice_system_instruction()
        self.assertIn("theslimfatty.com", voice_prompt)
        self.assertIn("default to 3 substantial", voice_prompt.lower())

    @patch("blog.services.post_ai.generate_text")
    def test_author_notes_included_when_provided_and_omitted_when_blank(self, mock_generate_text):
        mock_generate_text.return_value = (
            json.dumps(
                {
                    "intro_html": "<p>Rainy Sunday soup night.</p><p>Gone in ten minutes.</p>",
                    "meta_description": "Cozy homemade soup.",
                    "image_alt": "Steaming bowl of soup.",
                }
            ),
            "gemini-4-hydrogen",
        )

        # 1. Blank author_notes -> section omitted cleanly
        generate_post_fields(
            title="Tomato Basil Soup",
            recipe_html="<p>Tomatoes, basil, cream.</p>",
            author_notes="   ",
        )
        blank_prompt = mock_generate_text.call_args.args[0]
        self.assertNotIn("AUTHOR'S ROUGH NOTES", blank_prompt)

        # 2. Provided author_notes via admin endpoint -> included in prompt
        self.client.force_login(self.staff_user)
        url = reverse("admin:blog_post_generate_ai")
        resp = self.client.post(
            url,
            data=json.dumps(
                {
                    "title": "Tomato Basil Soup",
                    "recipe_html": "<p>Tomatoes, basil, cream.</p>",
                    "author_notes": "made this while watching Ratatouille w/ the kids, zero leftovers!!",
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200)
        notes_prompt = mock_generate_text.call_args.args[0]
        self.assertIn("AUTHOR'S ROUGH NOTES", notes_prompt)
        self.assertIn("watching Ratatouille", notes_prompt)
