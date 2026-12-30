from datetime import datetime, timezone
import io
import json
import os
import tempfile
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from blog.models import Post, PostImage, PostRating, Tag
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
            "ig_queue_order": "100",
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
            "ig_queue_order": "100",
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

    def test_postimage_versioned_collision_naming_v2_v3(self):
        img1 = PostImage.objects.create(
            post=self.post,
            image=_make_test_image("Mochi_Brownies_4.jpg", size=(1365, 2048)),
            order=1,
        )
        img2 = PostImage.objects.create(
            post=self.post,
            image=_make_test_image("Mochi_Brownies_4.jpg", size=(1365, 2048)),
            order=2,
        )
        img3 = PostImage.objects.create(
            post=self.post,
            image=_make_test_image("Mochi_Brownies_4.jpg", size=(1365, 2048)),
            order=3,
        )
        # Re-uploading an already _v2-named file increments cleanly to _v4 (never _v2_v2)
        img4 = PostImage.objects.create(
            post=self.post,
            image=_make_test_image("Mochi_Brownies_4_v2.jpg", size=(1365, 2048)),
            order=4,
        )

        self.assertEqual(img1.image.name, "images/Mochi_Brownies_4.jpg")
        self.assertEqual(img2.image.name, "images/Mochi_Brownies_4_v2.jpg")
        self.assertEqual(img3.image.name, "images/Mochi_Brownies_4_v3.jpg")
        self.assertEqual(img4.image.name, "images/Mochi_Brownies_4_v4.jpg")

    def test_postimage_save_and_delete_evict_postimg_dims_cache(self):
        img = PostImage.objects.create(
            post=self.post,
            image=_make_test_image("Mochi_Brownies_4.jpg", size=(1263, 2048)),
            order=1,
        )
        old_name = img.image.name
        old_key = f"postimg_dims:{old_name}"
        cache.set(old_key, (1263, 2048), timeout=86400)
        self.assertEqual(cache.get(old_key), (1263, 2048))

        # Replacing image evicts old cache key and saves under _v2
        img.image = _make_test_image("Mochi_Brownies_4.jpg", size=(1365, 2048))
        img.save()
        new_name = img.image.name
        new_key = f"postimg_dims:{new_name}"
        self.assertEqual(new_name, "images/Mochi_Brownies_4_v2.jpg")
        self.assertIsNone(cache.get(old_key))
        self.assertIsNone(cache.get(new_key))

        # Deleting PostImage also evicts its dimension cache key
        cache.set(new_key, (1365, 2048), timeout=86400)
        self.assertEqual(cache.get(new_key), (1365, 2048))
        img.delete()
        self.assertIsNone(cache.get(new_key))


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

        # Create 6 qualifying published posts with allow_ai_sampling=True (including post-Dec-2026)
        qualifying = []
        for idx in range(6):
            p = Post.objects.create(
                title=f"Qualifying Recipe {idx}",
                slug=f"qualifying-recipe-{idx}",
                author=self.staff_user,
                intro=long_intro,
                meta_description="Test meta.",
                status=1,
                allow_ai_sampling=True,
            )
            qualifying.append(p)

        # Non-qualifying: short intro
        short_post = Post.objects.create(
            title="Short Intro Post",
            slug="short-intro-post",
            author=self.staff_user,
            intro=short_intro,
            meta_description="Test meta.",
            status=1,
            allow_ai_sampling=True,
        )

        # Non-qualifying: AI-assisted post (allow_ai_sampling=False)
        ai_assisted_post = Post.objects.create(
            title="AI Assisted Post",
            slug="ai-assisted-post",
            author=self.staff_user,
            intro=long_intro,
            meta_description="Test meta.",
            status=1,
            allow_ai_sampling=False,
        )

        # Non-qualifying: draft post
        draft_post = Post.objects.create(
            title="Draft Post",
            slug="draft-post",
            author=self.staff_user,
            intro=long_intro,
            meta_description="Test meta.",
            status=0,
            allow_ai_sampling=True,
        )

        # Caps at 5, excludes excluded post, excludes short/draft/allow_ai_sampling=False posts
        excluded = qualifying[0]
        sampled = _fetch_random_voice_examples(exclude_post_id=excluded.pk, limit=5)
        self.assertEqual(len(sampled), 5)
        sampled_titles = {ex["title"] for ex in sampled}
        self.assertNotIn(excluded.title, sampled_titles)
        self.assertNotIn(short_post.title, sampled_titles)
        self.assertNotIn(ai_assisted_post.title, sampled_titles)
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


class InstagramQueueAndAdminTests(TestCase):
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
            username="ig_nicole",
            email="ig_nicole@example.com",
            password="test-password-123",
        )
        self.regular_user = User.objects.create_user(
            username="ig_reader",
            email="ig_reader@example.com",
            password="test-password-123",
        )

    def _create_post(self, title, slug, *, created_on=None, **kwargs):
        defaults = {
            "author": self.staff_user,
            "intro": "<p>Crispy golden perfection.</p>",
            "recipe": "<p>Flour, butter, sugar.</p>",
            "meta_description": "Test recipe meta.",
            "status": 0,
            "image": _make_test_image(f"{slug}.png"),
        }
        defaults.update(kwargs)
        post = Post.objects.create(title=title, slug=slug, **defaults)
        if created_on is not None:
            Post.objects.filter(pk=post.pk).update(created_on=created_on)
            post.refresh_from_db()
        return post

    @patch("blog.services.instagram.publish_photo_to_instagram")
    @patch("blog.services.instagram.generate_caption")
    def test_tier1_priority_queue_order_fifo_and_promotion(self, mock_gen_cap, mock_pub_photo):
        from django.core.management import call_command
        from blog.management.commands.publish_next_instagram import select_next_instagram_post

        mock_gen_cap.return_value = "Auto caption!\n\nFull recipe is up on the blog — link in bio! 🍩\n#One #Two #Three #Four #TheSlimFatty"
        mock_pub_photo.return_value = {"id": "meta-101"}

        # Scheduled posts: p_order10_older should beat p_order10_newer (FIFO) and p_order50
        p_order50 = self._create_post(
            "Order 50 Scheduled",
            "order-50-scheduled",
            status=2,
            ig_queue_order=50,
            created_on=datetime(2026, 11, 1, tzinfo=timezone.utc),
        )
        p_order10_newer = self._create_post(
            "Order 10 Newer",
            "order-10-newer",
            status=2,
            ig_queue_order=10,
            created_on=datetime(2026, 11, 5, tzinfo=timezone.utc),
        )
        p_order10_older = self._create_post(
            "Order 10 Older",
            "order-10-older",
            status=2,
            ig_queue_order=10,
            created_on=datetime(2026, 11, 2, tzinfo=timezone.utc),
        )
        # Ignored: post_to_instagram=False even with lower queue order
        self._create_post(
            "Disabled Scheduled",
            "disabled-scheduled",
            status=2,
            post_to_instagram=False,
            ig_queue_order=1,
            created_on=datetime(2026, 11, 1, tzinfo=timezone.utc),
        )
        # Published Tier 2 post should NOT be picked while Tier 1 has scheduled posts
        self._create_post(
            "Published Fallback",
            "published-fallback",
            status=1,
            post_to_instagram=True,
        )

        selected, tier = select_next_instagram_post()
        self.assertEqual(tier, "tier1_priority_queue")
        self.assertEqual(selected.pk, p_order10_older.pk)

        call_command("publish_next_instagram")
        p_order10_older.refresh_from_db()
        self.assertEqual(p_order10_older.status, 1)
        self.assertIsNotNone(p_order10_older.instagram_posted_at)
        self.assertIn("Auto caption!", p_order10_older.instagram_caption)
        mock_gen_cap.assert_called_once()
        mock_pub_photo.assert_called_once()

        # Next selection should pick p_order10_newer before p_order50
        next_selected, next_tier = select_next_instagram_post()
        self.assertEqual(next_tier, "tier1_priority_queue")
        self.assertEqual(next_selected.pk, p_order10_newer.pk)
        self.assertNotEqual(next_selected.pk, p_order50.pk)

    @patch("blog.services.instagram.publish_photo_to_instagram")
    @patch("blog.services.instagram.generate_caption")
    def test_tier1_meta_failure_keeps_status_scheduled_for_retry(self, mock_gen_cap, mock_pub_photo):
        from django.core.management import call_command

        mock_gen_cap.return_value = "Retry caption!\n\nFull recipe is up on the blog — link in bio! 🍩\n#A #B #C #D #TheSlimFatty"
        mock_pub_photo.side_effect = RuntimeError("Meta API 500")

        scheduled = self._create_post(
            "Scheduled Retry Post",
            "scheduled-retry-post",
            status=2,
            post_to_instagram=True,
            ig_queue_order=5,
        )

        call_command("publish_next_instagram")
        scheduled.refresh_from_db()
        self.assertEqual(scheduled.status, 2)
        self.assertIsNone(scheduled.instagram_posted_at)

    @patch("blog.services.instagram.publish_photo_to_instagram")
    @patch("blog.services.instagram.generate_caption")
    def test_tier2_dead_zone_fallback_and_caption_override(self, mock_gen_cap, mock_pub_photo):
        from django.core.management import call_command
        from blog.management.commands.publish_next_instagram import select_next_instagram_post

        mock_pub_photo.return_value = {"id": "meta-202"}

        # Regular draft (status=0 should not trigger Tier 1)
        self._create_post("Regular Draft", "regular-draft", status=0)
        # Published post with post_to_instagram=False (must be skipped)
        self._create_post(
            "Opted Out Published",
            "opted-out-published",
            status=1,
            post_to_instagram=False,
        )
        # Eligible Tier 2 post with custom instagram_caption override
        override_caption = "My hand-crafted custom caption! 🍪\n\nLink in bio!\n#Cookies #TheSlimFatty"
        eligible = self._create_post(
            "Eligible Tier 2",
            "eligible-tier-2",
            status=1,
            post_to_instagram=True,
            instagram_caption=override_caption,
        )

        selected, tier = select_next_instagram_post()
        self.assertEqual(tier, "tier2_dead_zone_fallback")
        self.assertEqual(selected.pk, eligible.pk)

        call_command("publish_next_instagram")
        eligible.refresh_from_db()
        self.assertIsNotNone(eligible.instagram_posted_at)
        self.assertEqual(eligible.instagram_caption, override_caption)
        mock_gen_cap.assert_not_called()
        mock_pub_photo.assert_called_once()
        self.assertEqual(mock_pub_photo.call_args.kwargs["caption"], override_caption)

    @patch("blog.services.instagram.publish_photo_to_instagram")
    @patch("blog.services.instagram.generate_caption")
    def test_publish_next_instagram_skips_within_cooldown_window(self, mock_gen_cap, mock_pub_photo):
        from datetime import timedelta
        from django.core.management import call_command
        from django.utils import timezone as dj_timezone

        recent_posted_at = dj_timezone.now() - timedelta(hours=2)
        recent = self._create_post(
            "Recently Posted Recipe",
            "recently-posted-recipe",
            status=1,
            post_to_instagram=True,
            instagram_posted_at=recent_posted_at,
            instagram_post_source="cron",
        )
        queued = self._create_post(
            "Queued Next Recipe",
            "queued-next-recipe",
            status=2,
            post_to_instagram=True,
            ig_queue_order=1,
        )

        out = io.StringIO()
        call_command("publish_next_instagram", stdout=out)

        queued.refresh_from_db()
        self.assertEqual(queued.status, 2)
        self.assertIsNone(queued.instagram_posted_at)
        mock_gen_cap.assert_not_called()
        mock_pub_photo.assert_not_called()

        output = out.getvalue()
        self.assertIn("Skipping scheduled Instagram publish", output)
        self.assertIn(str(recent.id), output)
        self.assertIn(recent.title, output)
        self.assertIn(recent.instagram_posted_at.isoformat(), output)

    @patch("blog.services.instagram.publish_photo_to_instagram")
    @patch("blog.services.instagram.generate_caption")
    def test_publish_next_instagram_proceeds_after_recent_manual_publish(self, mock_gen_cap, mock_pub_photo):
        from django.core.management import call_command
        from blog.services.instagram import publish_post_to_instagram

        mock_gen_cap.return_value = "Caption!\n\nFull recipe is up on the blog — link in bio! 🍩\n#One #Two #Three #Four #TheSlimFatty"
        mock_pub_photo.side_effect = [{"id": "meta-manual-1"}, {"id": "meta-cron-2"}]

        manual_post = self._create_post(
            "Manual Admin Recipe",
            "manual-admin-recipe",
            status=1,
            post_to_instagram=True,
        )
        queued = self._create_post(
            "Scheduled Cron Recipe",
            "scheduled-cron-recipe",
            status=2,
            post_to_instagram=True,
            ig_queue_order=1,
        )

        # Manual Admin publish records source="manual"
        publish_post_to_instagram(manual_post, dry_run=False, mark_published=False, source="manual")
        manual_post.refresh_from_db()
        self.assertIsNotNone(manual_post.instagram_posted_at)
        self.assertEqual(manual_post.instagram_post_source, "manual")

        # Subsequent scheduled cron run must NOT be blocked by the recent manual publish
        call_command("publish_next_instagram")
        queued.refresh_from_db()
        self.assertEqual(queued.status, 1)
        self.assertIsNotNone(queued.instagram_posted_at)
        self.assertEqual(queued.instagram_post_source, "cron")
        self.assertEqual(mock_pub_photo.call_count, 2)

    @patch("blog.services.instagram.publish_photo_to_instagram")
    @patch("blog.services.instagram.generate_caption")
    def test_publish_next_instagram_force_and_dry_run_bypass_cooldown(self, mock_gen_cap, mock_pub_photo):
        from datetime import timedelta
        from django.core.management import call_command
        from django.utils import timezone as dj_timezone

        mock_gen_cap.return_value = "Force caption!\n\nFull recipe is up on the blog — link in bio! 🍩\n#One #Two #Three #Four #TheSlimFatty"
        mock_pub_photo.return_value = {"id": "meta-404"}

        self._create_post(
            "Recent Post",
            "recent-post-bypass",
            status=1,
            post_to_instagram=True,
            instagram_posted_at=dj_timezone.now() - timedelta(hours=2),
            instagram_post_source="cron",
        )
        queued = self._create_post(
            "Bypass Queued Recipe",
            "bypass-queued-recipe",
            status=2,
            post_to_instagram=True,
            ig_queue_order=1,
        )

        # --dry-run bypasses cooldown and previews without mutating DB or calling Meta
        dry_out = io.StringIO()
        call_command("publish_next_instagram", "--dry-run", stdout=dry_out)
        queued.refresh_from_db()
        self.assertEqual(queued.status, 2)
        self.assertIsNone(queued.instagram_posted_at)
        mock_pub_photo.assert_not_called()
        self.assertIn("CAROUSEL DRY RUN PREVIEW", dry_out.getvalue())
        self.assertIn(queued.title, dry_out.getvalue())

        # --force bypasses cooldown and publishes
        force_out = io.StringIO()
        call_command("publish_next_instagram", "--force", stdout=force_out)
        queued.refresh_from_db()
        self.assertEqual(queued.status, 1)
        self.assertIsNotNone(queued.instagram_posted_at)
        self.assertEqual(queued.instagram_post_source, "cron")
        mock_pub_photo.assert_called_once()

    @patch("blog.services.instagram.publish_photo_to_instagram")
    @patch("blog.services.instagram.generate_caption")
    def test_publish_next_instagram_proceeds_outside_cooldown_window(self, mock_gen_cap, mock_pub_photo):
        from datetime import timedelta
        from django.core.management import call_command
        from django.utils import timezone as dj_timezone

        mock_gen_cap.return_value = "Outside cooldown caption!\n\nFull recipe is up on the blog — link in bio! 🍩\n#One #Two #Three #Four #TheSlimFatty"
        mock_pub_photo.return_value = {"id": "meta-505"}

        self._create_post(
            "Older Posted Recipe",
            "older-posted-recipe",
            status=1,
            post_to_instagram=True,
            instagram_posted_at=dj_timezone.now() - timedelta(hours=13),
            instagram_post_source="cron",
        )
        queued = self._create_post(
            "Ready Queued Recipe",
            "ready-queued-recipe",
            status=2,
            post_to_instagram=True,
            ig_queue_order=1,
        )

        call_command("publish_next_instagram")
        queued.refresh_from_db()
        self.assertEqual(queued.status, 1)
        self.assertIsNotNone(queued.instagram_posted_at)
        self.assertEqual(queued.instagram_post_source, "cron")
        mock_pub_photo.assert_called_once()

    @patch("blog.management.commands.publish_next_instagram.select_next_instagram_post")
    @patch("blog.management.commands.publish_next_instagram.pg_advisory_lock")
    def test_publish_next_instagram_skips_when_cron_advisory_lock_busy(self, mock_lock, mock_select):
        from django.core.management import call_command

        mock_lock.return_value.__enter__.return_value = False
        mock_lock.return_value.__exit__.return_value = False

        out = io.StringIO()
        call_command("publish_next_instagram", stdout=out)

        mock_select.assert_not_called()
        self.assertIn("already in progress", out.getvalue())

    @patch("blog.services.instagram.publish_photo_to_instagram")
    @patch("blog.services.instagram.generate_caption")
    def test_publish_post_to_instagram_manual_admin_not_blocked_by_cooldown(self, mock_gen_cap, mock_pub_photo):
        from datetime import timedelta
        from django.utils import timezone as dj_timezone
        from blog.services.instagram import publish_post_to_instagram

        mock_gen_cap.return_value = "Manual admin caption!\n\nLink in bio!\n#A #B #C #D #TheSlimFatty"
        mock_pub_photo.return_value = {"id": "meta-606"}

        self._create_post(
            "Recent Cron Post",
            "recent-cron-post",
            status=1,
            post_to_instagram=True,
            instagram_posted_at=dj_timezone.now() - timedelta(minutes=15),
            instagram_post_source="cron",
        )
        manual_post = self._create_post(
            "Manual Admin Post",
            "manual-admin-post",
            status=1,
            post_to_instagram=True,
        )

        result = publish_post_to_instagram(manual_post, dry_run=False, mark_published=False)
        manual_post.refresh_from_db()
        self.assertEqual(result["id"], "meta-606")
        self.assertIsNotNone(manual_post.instagram_posted_at)
        self.assertEqual(manual_post.instagram_post_source, "manual")
        mock_pub_photo.assert_called_once()

    @patch("blog.services.instagram.publish_photo_to_instagram")
    @patch("blog.services.instagram.generate_caption")
    def test_publish_post_to_instagram_does_not_save_posted_at_on_meta_error(self, mock_gen_cap, mock_pub_photo):
        from blog.services.instagram import publish_post_to_instagram

        mock_gen_cap.return_value = "Will fail caption!\n\nLink in bio!\n#A #B #C #D #TheSlimFatty"
        mock_pub_photo.side_effect = RuntimeError("Meta Graph API 500")

        post = self._create_post(
            "Meta Failure Post",
            "meta-failure-post",
            status=2,
            post_to_instagram=True,
        )

        with self.assertRaises(RuntimeError):
            publish_post_to_instagram(post, dry_run=False, mark_published=True, source="cron")

        self.assertIsNone(post.instagram_posted_at)
        self.assertEqual(post.instagram_post_source, "")
        post.refresh_from_db()
        self.assertIsNone(post.instagram_posted_at)
        self.assertEqual(post.instagram_post_source, "")
        self.assertEqual(post.status, 2)

    @patch("blog.admin.publish_post_to_instagram")
    def test_admin_publish_now_on_save_triggers_only_when_published_and_unposted(self, mock_publish):
        mock_publish.return_value = {
            "id": "meta-303",
            "slides": 1,
            "caption": "Saved caption",
            "posted_at": datetime(2026, 12, 7, 18, 0, tzinfo=timezone.utc),
        }
        self.client.force_login(self.staff_user)

        draft = self._create_post(
            "Save Flow Recipe",
            "save-flow-recipe",
            status=0,
            post_to_instagram=True,
        )
        change_url = reverse("admin:blog_post_change", args=[draft.pk])

        base_data = {
            "title": draft.title,
            "slug": draft.slug,
            "category": draft.category,
            "author": self.staff_user.pk,
            "intro": draft.intro,
            "recipe": draft.recipe,
            "meta_description": draft.meta_description,
            "image_alt": "Cover alt",
            "status": "0",
            "post_to_instagram": "on",
            "ig_queue_order": "100",
            "instagram_caption": "",
            "postimage_set-TOTAL_FORMS": "0",
            "postimage_set-INITIAL_FORMS": "0",
            "postimage_set-MIN_NUM_FORMS": "0",
            "postimage_set-MAX_NUM_FORMS": "1000",
            "_continue": "Save and continue editing",
        }

        # 1. Saving as Draft -> does NOT publish to IG
        resp_draft = self.client.post(change_url, base_data)
        self.assertEqual(resp_draft.status_code, 302)
        mock_publish.assert_not_called()

        # 2. Saving as Scheduled (status=2) -> does NOT publish to IG on save
        sched_data = dict(base_data, status="2", post_to_instagram="on")
        resp_sched = self.client.post(change_url, sched_data)
        self.assertEqual(resp_sched.status_code, 302)
        mock_publish.assert_not_called()

        # 3. Transitioning Draft/Scheduled -> Publish with post_to_instagram=False -> does NOT publish to IG
        no_ig_data = dict(base_data, status="1")
        no_ig_data.pop("post_to_instagram")
        resp_no_ig = self.client.post(change_url, no_ig_data)
        self.assertEqual(resp_no_ig.status_code, 302)
        mock_publish.assert_not_called()

        # 4. Saving an ALREADY-published unposted post (status 1 -> 1) even with post_to_instagram=True -> does NOT publish to IG
        already_pub_data = dict(base_data, status="1", post_to_instagram="on")
        resp_already_pub = self.client.post(change_url, already_pub_data)
        self.assertEqual(resp_already_pub.status_code, 302)
        mock_publish.assert_not_called()

        # 5. Transitioning Draft (0) -> Publish (1) with post_to_instagram=True -> triggers Publish Now
        draft2 = self._create_post(
            "Draft To Publish Recipe",
            "draft-to-publish-recipe",
            status=0,
            post_to_instagram=True,
        )
        draft2_url = reverse("admin:blog_post_change", args=[draft2.pk])
        draft2_pub_data = dict(
            base_data,
            title=draft2.title,
            slug=draft2.slug,
            status="1",
            post_to_instagram="on",
        )
        resp_transition = self.client.post(draft2_url, draft2_pub_data)
        self.assertEqual(resp_transition.status_code, 302)
        self.assertEqual(mock_publish.call_count, 1)

        # 6. Creating a NEW post directly as Publish (1) with post_to_instagram=True -> triggers Publish Now
        add_url = reverse("admin:blog_post_add")
        new_pub_data = dict(
            base_data,
            title="Brand New Published Recipe",
            slug="brand-new-published-recipe",
            status="1",
            post_to_instagram="on",
            image=_make_test_image("brand_new_pub.png"),
        )
        resp_new_pub = self.client.post(add_url, new_pub_data)
        self.assertEqual(resp_new_pub.status_code, 302)
        self.assertEqual(mock_publish.call_count, 2)

    @patch("blog.admin.publish_post_to_instagram")
    @patch("blog.admin.generate_caption")
    def test_admin_preview_caption_and_force_post_endpoints(self, mock_gen_cap, mock_publish):
        mock_gen_cap.return_value = "Preview caption!\n\nFull recipe is up on the blog — link in bio! 🍩\n#A #B #C #D #TheSlimFatty"
        mock_publish.return_value = {
            "id": "meta-404",
            "slides": 2,
            "caption": "Forced caption",
            "posted_at": datetime(2026, 12, 7, 19, 0, tzinfo=timezone.utc),
        }

        draft = self._create_post("Draft For Force", "draft-for-force", status=0)
        published_opt_out = self._create_post(
            "Published Opt Out",
            "published-opt-out",
            status=1,
            post_to_instagram=False,
        )

        preview_url = reverse("admin:blog_post_ig_preview_caption")
        force_draft_url = reverse("admin:blog_post_ig_force_post", args=[draft.pk])
        force_pub_url = reverse("admin:blog_post_ig_force_post", args=[published_opt_out.pk])

        # Non-staff rejected
        self.client.force_login(self.regular_user)
        self.assertEqual(self.client.post(preview_url, data="{}", content_type="application/json").status_code, 302)
        self.assertEqual(self.client.post(force_pub_url, data="{}", content_type="application/json").status_code, 302)

        # Staff: Preview AI Caption returns caption without mutating DB or publishing
        self.client.force_login(self.staff_user)
        prev_resp = self.client.post(
            preview_url,
            data=json.dumps({"title": "Matcha Cookies", "intro_html": "<p>Chewy</p>", "recipe_html": "<p>Matcha</p>"}),
            content_type="application/json",
        )
        self.assertEqual(prev_resp.status_code, 200)
        self.assertIn("Preview caption!", prev_resp.json()["caption"])
        mock_publish.assert_not_called()

        # Staff: Force Post rejects drafts and scheduled posts with 400
        scheduled = self._create_post("Scheduled For Force", "scheduled-for-force", status=2)
        force_sched_url = reverse("admin:blog_post_ig_force_post", args=[scheduled.pk])
        draft_resp = self.client.post(force_draft_url, data="{}", content_type="application/json")
        self.assertEqual(draft_resp.status_code, 400)
        sched_resp = self.client.post(force_sched_url, data="{}", content_type="application/json")
        self.assertEqual(sched_resp.status_code, 400)
        mock_publish.assert_not_called()

        # Staff: Force Post rejects already-posted recipes with 400 (no double-posting)
        already_posted = self._create_post(
            "Already Posted",
            "already-posted",
            status=1,
            instagram_posted_at=datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc),
        )
        force_already_url = reverse("admin:blog_post_ig_force_post", args=[already_posted.pk])
        already_resp = self.client.post(force_already_url, data="{}", content_type="application/json")
        self.assertEqual(already_resp.status_code, 400)
        mock_publish.assert_not_called()

        # Staff: Post to Instagram Now publishes an already-published unposted recipe even if post_to_instagram=False
        pub_resp = self.client.post(force_pub_url, data="{}", content_type="application/json")
        self.assertEqual(pub_resp.status_code, 200)
        self.assertEqual(pub_resp.json()["id"], "meta-404")
        mock_publish.assert_called_once()

    def test_post_to_instagram_hidden_only_for_already_published_posts(self):
        self.client.force_login(self.staff_user)

        draft = self._create_post("Visibility Draft", "visibility-draft", status=0)
        scheduled = self._create_post("Visibility Scheduled", "visibility-scheduled", status=2)
        published = self._create_post(
            "Visibility Published",
            "visibility-published",
            status=1,
            post_to_instagram=True,
        )

        # New post, Draft, and Scheduled all show post_to_instagram checkbox
        add_resp = self.client.get(reverse("admin:blog_post_add"))
        self.assertEqual(add_resp.status_code, 200)
        self.assertContains(add_resp, 'id="id_post_to_instagram"')

        draft_resp = self.client.get(reverse("admin:blog_post_change", args=[draft.pk]))
        self.assertEqual(draft_resp.status_code, 200)
        self.assertContains(draft_resp, 'id="id_post_to_instagram"')

        sched_resp = self.client.get(reverse("admin:blog_post_change", args=[scheduled.pk]))
        self.assertEqual(sched_resp.status_code, 200)
        self.assertContains(sched_resp, 'id="id_post_to_instagram"')

        # Already-published post hides post_to_instagram but keeps caption + Post to Instagram Now URL
        pub_url = reverse("admin:blog_post_change", args=[published.pk])
        pub_resp = self.client.get(pub_url)
        self.assertEqual(pub_resp.status_code, 200)
        self.assertNotContains(pub_resp, 'id="id_post_to_instagram"')
        self.assertContains(pub_resp, 'id="id_instagram_caption"')
        self.assertContains(pub_resp, "data-ig-force-post-url=")

        # Saving an already-published post preserves its existing post_to_instagram DB value
        save_resp = self.client.post(
            pub_url,
            {
                "title": published.title,
                "slug": published.slug,
                "category": published.category,
                "author": self.staff_user.pk,
                "intro": published.intro,
                "recipe": published.recipe,
                "meta_description": published.meta_description,
                "image_alt": "Cover alt",
                "status": "1",
                "allow_ai_sampling": "on",
                "ig_queue_order": "100",
                "instagram_caption": "",
                "postimage_set-TOTAL_FORMS": "0",
                "postimage_set-INITIAL_FORMS": "0",
                "postimage_set-MIN_NUM_FORMS": "0",
                "postimage_set-MAX_NUM_FORMS": "1000",
                "_continue": "Save and continue editing",
            },
        )
        self.assertEqual(save_resp.status_code, 302)
        published.refresh_from_db()
        self.assertTrue(published.post_to_instagram)

    @patch("blog.services.instagram.publish_carousel_to_instagram")
    @patch("blog.services.instagram.publish_photo_to_instagram")
    @patch("blog.services.instagram.generate_caption")
    def test_instagram_service_already_posted_and_empty_image_guards(
        self, mock_gen_cap, mock_pub_photo, mock_pub_carousel
    ):
        from django.conf import settings as django_settings
        from blog.services.instagram import publish_post_to_instagram, resolve_post_image_urls

        self.assertRegex(django_settings.APP_VERSION, r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$")
        mock_gen_cap.return_value = (
            "Guard caption!\n\nFull recipe is up on the blog — link in bio! 🍩\n"
            "#A #B #C #D #TheSlimFatty"
        )
        mock_pub_photo.return_value = {"id": "meta-single-1"}

        # 1. Service-level already-posted guard blocks even a stale in-memory Post object
        stale_post = self._create_post("Stale Posted", "stale-posted", status=1)
        Post.objects.filter(pk=stale_post.pk).update(
            instagram_posted_at=datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
        )
        self.assertIsNone(stale_post.instagram_posted_at)  # stale in-memory copy
        with self.assertRaises(ValueError):
            publish_post_to_instagram(stale_post, dry_run=False)
        mock_pub_photo.assert_not_called()
        mock_pub_carousel.assert_not_called()

        # 2. Hero image + blank PostImage row -> single photo (never broken carousel)
        hero_only = self._create_post("Hero With Blank Inline", "hero-with-blank-inline", status=1)
        PostImage.objects.create(post=hero_only, image="", order=1)
        PostImage.objects.create(post=hero_only, image=None, order=2)
        urls = resolve_post_image_urls(hero_only)
        self.assertEqual(len(urls), 1)
        res = publish_post_to_instagram(hero_only, dry_run=False)
        self.assertEqual(res["slides"], 1)
        mock_pub_photo.assert_called_once()
        mock_pub_carousel.assert_not_called()

        # 3. No hero image + only blank PostImage rows -> ValueError (400 in ig_force_post_view)
        no_img_post = Post.objects.create(
            title="No Images At All",
            slug="no-images-at-all",
            author=self.staff_user,
            intro="<p>No photos yet.</p>",
            recipe="<p>Water.</p>",
            meta_description="No photo meta.",
            status=1,
            image="",
        )
        PostImage.objects.create(post=no_img_post, image="", order=1)
        self.assertEqual(resolve_post_image_urls(no_img_post), [])

        self.client.force_login(self.staff_user)
        force_resp = self.client.post(
            reverse("admin:blog_post_ig_force_post", args=[no_img_post.pk]),
            data="{}",
            content_type="application/json",
        )
        self.assertEqual(force_resp.status_code, 400)

    @patch("blog.admin.publish_post_to_instagram")
    def test_status_transitions_1_to_0_and_1_to_2_and_already_posted_republish(self, mock_publish):
        from blog.management.commands.publish_next_instagram import select_next_instagram_post

        self.client.force_login(self.staff_user)

        # Unposted published post -> hides post_to_instagram
        pub_post = self._create_post(
            "Transition Post",
            "transition-post",
            status=1,
            post_to_instagram=True,
            ig_queue_order=5,
        )
        url = reverse("admin:blog_post_change", args=[pub_post.pk])
        self.assertNotContains(self.client.get(url), 'id="id_post_to_instagram"')

        base_data = {
            "title": pub_post.title,
            "slug": pub_post.slug,
            "category": pub_post.category,
            "author": self.staff_user.pk,
            "intro": pub_post.intro,
            "recipe": pub_post.recipe,
            "meta_description": pub_post.meta_description,
            "image_alt": "Alt",
            "allow_ai_sampling": "on",
            "ig_queue_order": "5",
            "instagram_caption": "",
            "postimage_set-TOTAL_FORMS": "0",
            "postimage_set-INITIAL_FORMS": "0",
            "postimage_set-MIN_NUM_FORMS": "0",
            "postimage_set-MAX_NUM_FORMS": "1000",
            "_continue": "Save and continue editing",
        }

        # 1 -> 0 (Publish -> Draft): no IG publish, restores post_to_instagram visibility, not in Tier 1
        resp_to_draft = self.client.post(url, dict(base_data, status="0"))
        self.assertEqual(resp_to_draft.status_code, 302)
        mock_publish.assert_not_called()
        self.assertContains(self.client.get(url), 'id="id_post_to_instagram"')
        selected, tier = select_next_instagram_post()
        self.assertNotEqual(tier, "tier1_priority_queue")

        # Move back to Publish (status=1) with post_to_instagram=False, then 1 -> 2 (Publish -> Scheduled)
        pub_post.status = 1
        pub_post.post_to_instagram = True
        pub_post.save(update_fields=["status", "post_to_instagram"])

        # Add a higher-order scheduled post to verify queue ordering when pub_post transitions 1 -> 2
        self._create_post(
            "Later Queue Post",
            "later-queue-post",
            status=2,
            post_to_instagram=True,
            ig_queue_order=20,
        )

        resp_to_sched = self.client.post(url, dict(base_data, status="2"))
        self.assertEqual(resp_to_sched.status_code, 302)
        mock_publish.assert_not_called()
        self.assertContains(self.client.get(url), 'id="id_post_to_instagram"')
        selected, tier = select_next_instagram_post()
        self.assertEqual(tier, "tier1_priority_queue")
        self.assertEqual(selected.pk, pub_post.pk)

        # Already-posted post transitioned 0 -> 1 never re-publishes to IG
        already_posted = self._create_post(
            "Already Posted Draft",
            "already-posted-draft",
            status=0,
            post_to_instagram=True,
            instagram_posted_at=datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc),
        )
        ap_url = reverse("admin:blog_post_change", args=[already_posted.pk])
        ap_resp = self.client.post(
            ap_url,
            dict(
                base_data,
                title=already_posted.title,
                slug=already_posted.slug,
                status="1",
                post_to_instagram="on",
            ),
        )
        self.assertEqual(ap_resp.status_code, 302)
        mock_publish.assert_not_called()

    def test_global_admin_css_loaded_across_admin_pages(self):
        from django.conf import settings as django_settings

        self.assertRegex(django_settings.APP_VERSION, r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$")
        self.client.force_login(self.staff_user)

        for url_name in ("admin:blog_tag_changelist", "admin:accounts_customuser_changelist"):
            resp = self.client.get(reverse(url_name))
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, "admin/css/custom_admin.css")

    def test_changelist_status_badges_and_featured_toggle_markup(self):
        self.client.force_login(self.staff_user)

        draft = self._create_post("Badge Draft", "badge-draft", status=0)
        self._create_post("Badge Scheduled", "badge-scheduled", status=2)
        self._create_post("Badge Published", "badge-published", status=1)

        changelist_resp = self.client.get(reverse("admin:blog_post_changelist"))
        self.assertEqual(changelist_resp.status_code, 200)
        self.assertContains(changelist_resp, '<span class="tsf-status-badge is-draft">Draft</span>')
        self.assertContains(changelist_resp, '<span class="tsf-status-badge is-scheduled">Scheduled</span>')
        self.assertContains(changelist_resp, '<span class="tsf-status-badge is-published">Publish</span>')
        self.assertContains(changelist_resp, "field-is_featured")
        self.assertContains(changelist_resp, "action-select")

        # Post change form still renders underlying #id_status select with all 3 choices + JS/CSS
        change_resp = self.client.get(reverse("admin:blog_post_change", args=[draft.pk]))
        self.assertEqual(change_resp.status_code, 200)
        self.assertContains(change_resp, 'id="id_status"')
        self.assertContains(change_resp, "admin/js/post_ai_assistant.js")
        self.assertContains(change_resp, "admin/css/custom_admin.css", count=1)
        self.assertNotContains(change_resp, "admin/css/custom_prose.css")
        self.assertNotContains(change_resp, "admin/css/post_admin_v1.css")

    def test_admin_palette_bootstrap_and_toggle_script_loaded(self):
        self.client.force_login(self.staff_user)

        for url_name in ("admin:blog_post_changelist", "admin:blog_tag_changelist"):
            resp = self.client.get(reverse(url_name))
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, "tsf_admin_palette")
            self.assertContains(resp, "admin/js/admin_palette.js")

    def test_tag_changelist_default_alpha_and_newest_first_toggle(self):
        from blog.models import Tag

        self.client.force_login(self.staff_user)
        older_tag = Tag.objects.create(name="Alpha Older Tag", slug="alpha-older-tag")
        newer_tag = Tag.objects.create(name="Zeta Newer Tag", slug="zeta-newer-tag")

        # Model Meta.ordering remains alphabetical
        self.assertEqual(list(Tag.objects.values_list("pk", flat=True)), [older_tag.pk, newer_tag.pk])

        # Default Tags changelist uses Tag.Meta.ordering (A-Z) and shows Newest First toggle
        tag_url = reverse("admin:blog_tag_changelist")
        default_resp = self.client.get(tag_url)
        self.assertEqual(default_resp.status_code, 200)
        default_html = default_resp.content.decode("utf-8")
        self.assertIn("model-tag", default_html)
        self.assertIn("action-select", default_html)
        self.assertIn("tsf-sort-toggle", default_html)
        self.assertIn("?sort=newest", default_html)
        self.assertLess(default_html.index("Alpha Older Tag"), default_html.index("Zeta Newer Tag"))

        # ?sort=newest sorts newest-first (-id) without ?e=1 redirect and marks toggle active
        newest_resp = self.client.get(tag_url + "?sort=newest")
        self.assertEqual(newest_resp.status_code, 200)
        newest_html = newest_resp.content.decode("utf-8")
        self.assertIn("tsf-sort-toggle is-active", newest_html)
        self.assertLess(newest_html.index("Zeta Newer Tag"), newest_html.index("Alpha Older Tag"))


class DonutRatingTests(TestCase):
    def setUp(self):
        cache.clear()
        self.author = User.objects.create_user(
            username="donut_author",
            email="donut@example.com",
            password="test-password-123",
        )
        self.post = Post.objects.create(
            title="Glazed Donut Test",
            slug="glazed-donut-test",
            author=self.author,
            intro="<p>Fresh glazed donuts.</p>",
            recipe="<p>1 cup flour</p>",
            meta_description="Test meta description for donut rating.",
            status=1,
            image="images/test-donut.jpg",
        )
        self.rate_url = reverse("rate_post", args=[self.post.slug])

    def test_ip_hash_deduplication_and_atomic_vote_updates(self):
        self.assertEqual(self.post.average_rating, 0)

        # First vote from IP 1: 5 donuts -> count=1, avg=5.0
        resp1 = self.client.post(
            self.rate_url,
            data=json.dumps({"rating": 5}),
            content_type="application/json",
            REMOTE_ADDR="203.0.113.10",
        )
        self.assertEqual(resp1.status_code, 200)
        self.assertEqual(resp1.json(), {"average": 5.0, "count": 1})

        # Same IP votes again (e.g. cleared localStorage / Incognito): updates existing vote, count stays 1
        resp2 = self.client.post(
            self.rate_url,
            data=json.dumps({"rating": 3}),
            content_type="application/json",
            REMOTE_ADDR="203.0.113.10",
        )
        self.assertEqual(resp2.status_code, 200)
        self.assertEqual(resp2.json(), {"average": 3.0, "count": 1})
        self.assertEqual(PostRating.objects.filter(post=self.post).count(), 1)

        # Raw IP is never stored in PostRating.ip_hash (salted 64-char SHA-256 hex digest)
        stored_hash = PostRating.objects.get(post=self.post).ip_hash
        self.assertEqual(len(stored_hash), 64)
        self.assertNotIn("203.0.113.10", stored_hash)

        # Different IP votes 4 -> count=2, sum=7, avg=3.5
        resp3 = self.client.post(
            self.rate_url,
            data=json.dumps({"rating": 4}),
            content_type="application/json",
            REMOTE_ADDR="198.51.100.22",
        )
        self.assertEqual(resp3.status_code, 200)
        self.assertEqual(resp3.json(), {"average": 3.5, "count": 2})

        # X-Forwarded-For leftmost IP counts as a 3rd distinct voter (5 -> sum=12, count=3, avg=4.0)
        resp4 = self.client.post(
            self.rate_url,
            data=json.dumps({"rating": 5}),
            content_type="application/json",
            HTTP_X_FORWARDED_FOR="192.0.2.55, 10.0.0.1",
            REMOTE_ADDR="10.0.0.1",
        )
        self.assertEqual(resp4.status_code, 200)
        self.assertEqual(resp4.json(), {"average": 4.0, "count": 3})

        self.post.refresh_from_db()
        self.assertEqual(self.post.rating_sum, 12)
        self.assertEqual(self.post.rating_count, 3)
        self.assertEqual(self.post.average_rating, 4.0)

    def test_rate_post_burst_throttling_returns_429(self):
        for idx in range(15):
            rating = (idx % 5) + 1
            resp = self.client.post(
                self.rate_url,
                data=json.dumps({"rating": rating}),
                content_type="application/json",
                REMOTE_ADDR="203.0.113.99",
            )
            self.assertEqual(resp.status_code, 200)

        throttled = self.client.post(
            self.rate_url,
            data=json.dumps({"rating": 5}),
            content_type="application/json",
            REMOTE_ADDR="203.0.113.99",
        )
        self.assertEqual(throttled.status_code, 429)

        # A different IP is unaffected by the first IP's throttle bucket
        other_ip = self.client.post(
            self.rate_url,
            data=json.dumps({"rating": 5}),
            content_type="application/json",
            REMOTE_ADDR="198.51.100.77",
        )
        self.assertEqual(other_ip.status_code, 200)

    def test_rate_post_validation_and_method_not_allowed(self):
        get_resp = self.client.get(self.rate_url)
        self.assertEqual(get_resp.status_code, 405)

        for bad_payload in (
            {"rating": 0},
            {"rating": 6},
            {"rating": True},
            {"rating": "5"},
            {},
        ):
            bad_resp = self.client.post(
                self.rate_url,
                data=json.dumps(bad_payload),
                content_type="application/json",
            )
            self.assertEqual(bad_resp.status_code, 400, f"Expected 400 for {bad_payload}")

        malformed = self.client.post(
            self.rate_url,
            data="{not-json",
            content_type="application/json",
        )
        self.assertEqual(malformed.status_code, 400)

    def test_post_detail_renders_external_js_popover_and_conditional_json_ld(self):
        import re

        # Unrated: external JS loaded, inline window.donutRating removed, no AggregateRating in JSON-LD
        resp = self.client.get(self.post.get_absolute_url())
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, '@click="togglePopover()"')
        self.assertContains(resp, 'x-show="open"')
        self.assertContains(resp, "x-cloak")
        self.assertContains(resp, 'id="donut-rating"')
        self.assertContains(resp, "py-4 border-t border-stone-200 dark:border-stone-800 rounded-none")
        self.assertContains(resp, "sm:justify-between sm:gap-6")
        self.assertContains(resp, "js/donut-rating.js")
        self.assertNotContains(resp, "window.donutRating")
        self.assertContains(resp, self.rate_url)
        self.assertContains(resp, "Rate this recipe")
        self.assertNotContains(resp, '"aggregateRating"')

        unrated_html = resp.content.decode("utf-8")
        ld_match = re.search(
            r'<script type="application/ld\+json">(.*?)</script>',
            unrated_html,
            re.DOTALL,
        )
        self.assertIsNotNone(ld_match)
        unrated_ld = json.loads(ld_match.group(1))
        self.assertEqual(unrated_ld["@type"], "Recipe")
        self.assertNotIn("aggregateRating", unrated_ld)

        # Rated (1 rating of 5): SSR summary shows 5.0 and JSON-LD includes valid AggregateRating
        Post.objects.filter(pk=self.post.pk).update(rating_sum=5, rating_count=1)
        rated_resp = self.client.get(self.post.get_absolute_url())
        self.assertEqual(rated_resp.status_code, 200)
        self.assertContains(rated_resp, "5.0 (1)")
        self.assertContains(rated_resp, "5.0 / 5 from 1 rating")

        rated_html = rated_resp.content.decode("utf-8")
        rated_ld_match = re.search(
            r'<script type="application/ld\+json">(.*?)</script>',
            rated_html,
            re.DOTALL,
        )
        self.assertIsNotNone(rated_ld_match)
        rated_ld = json.loads(rated_ld_match.group(1))
        self.assertEqual(
            rated_ld["aggregateRating"],
            {
                "@type": "AggregateRating",
                "ratingValue": "5.0",
                "ratingCount": 1,
                "bestRating": "5",
                "worstRating": "1",
            },
        )


class PinterestPipelineTests(TestCase):
    def setUp(self):
        self.author = User.objects.create_user(
            username="pin_author",
            email="pin@example.com",
            password="test-password-123",
            is_staff=True,
            is_superuser=True,
        )

    def _create_post(self, title, slug, *, status=1, category="mains", **extra):
        defaults = {
            "title": title,
            "slug": slug,
            "author": self.author,
            "category": category,
            "intro": "<p>Crispy golden edges with a fluffy center. Perfect for weekend breakfast.</p>",
            "recipe": "<ul><li>2 cups flour</li></ul>",
            "meta_description": f"Easy homemade {title.lower()} recipe from scratch.",
            "status": status,
            "image": f"images/{slug}.jpg",
            "image_alt": f"{title} on a plate",
        }
        defaults.update(extra)
        return Post.objects.create(**defaults)

    def _make_image_bytes(self, width, height, color=(200, 120, 80)):
        from io import BytesIO
        from PIL import Image

        buf = BytesIO()
        Image.new("RGB", (width, height), color=color).save(buf, format="JPEG")
        return buf.getvalue()

    def test_selection_ignores_draft_scheduled_opted_out_and_already_pinned(self):
        from datetime import timedelta
        from django.utils import timezone
        from blog.management.commands.publish_next_pinterest import select_next_pinterest_post

        now = timezone.now()
        self._create_post("Draft Post", "draft-pin", status=0)
        self._create_post("Scheduled Post", "sched-pin", status=2)
        self._create_post("Opted Out", "optout-pin", status=1, post_to_pinterest=False)
        self._create_post("Already Pinned", "done-pin", status=1, pinterest_posted_at=now)

        candidate, tier = select_next_pinterest_post(now=now)
        self.assertIsNone(candidate)
        self.assertIsNone(tier)

        # Two older backlog posts (>14 days old) -> oldest-first FIFO
        old_a = self._create_post("Oldest Recipe", "oldest-pin", status=1)
        old_b = self._create_post("Second Oldest", "second-oldest-pin", status=1)
        Post.objects.filter(pk=old_a.pk).update(created_on=now - timedelta(days=60))
        Post.objects.filter(pk=old_b.pk).update(created_on=now - timedelta(days=30))

        candidate, tier = select_next_pinterest_post(now=now)
        self.assertEqual(candidate.pk, old_a.pk)
        self.assertEqual(tier, "fifo_backlog")

        # Add a recently published post (within 14 days) -> prioritized ahead of FIFO backlog
        recent = self._create_post("Brand New Waffles", "brand-new-waffles", status=1)
        Post.objects.filter(pk=recent.pk).update(created_on=now - timedelta(days=2))

        candidate, tier = select_next_pinterest_post(now=now)
        self.assertEqual(candidate.pk, recent.pk)
        self.assertEqual(tier, "recent_published")

        # Random flag picks from eligible pool
        rand_candidate, rand_tier = select_next_pinterest_post(now=now, random_mode=True)
        self.assertIn(rand_candidate.pk, {old_a.pk, old_b.pk, recent.pk})
        self.assertEqual(rand_tier, "random_backlog")

    def test_crop_image_to_2_3_and_5_slide_cap(self):
        from io import BytesIO
        from PIL import Image
        from blog.services.pinterest import (
            SLIDE_HEIGHT,
            SLIDE_WIDTH,
            crop_image_to_pinterest_2_3,
            resolve_post_source_images,
        )

        # Landscape and portrait inputs both produce exact 1000x1500 RGB JPEG
        for dims in [(1600, 900), (800, 1600)]:
            out_bytes = crop_image_to_pinterest_2_3(self._make_image_bytes(*dims))
            with Image.open(BytesIO(out_bytes)) as img:
                self.assertEqual(img.size, (SLIDE_WIDTH, SLIDE_HEIGHT))
                self.assertEqual(img.mode, "RGB")
                self.assertEqual(img.format, "JPEG")

        # Hero + 6 gallery images -> capped at 5 slides in (order, id) order
        post = self._create_post("Seven Photo Post", "seven-photo-post", status=1)
        for i in range(6):
            PostImage.objects.create(
                post=post,
                image=f"images/gal_{i}.jpg",
                order=6 - i,
            )
        sources = resolve_post_source_images(post)
        self.assertEqual(len(sources), 5)
        self.assertEqual(sources[0][0], "images/seven-photo-post.jpg")
        self.assertEqual(sources[1][0], "images/gal_5.jpg")

    def test_metadata_payload_and_board_resolution(self):
        from blog.services.pinterest import (
            build_pin_payload,
            build_pinterest_metadata,
            resolve_board_id,
        )

        post = self._create_post("Homemade Waffles", "homemade-waffles", status=1, category="breakfast")
        meta = build_pinterest_metadata(post)
        self.assertEqual(meta["link"], "https://theslimfatty.com/homemade-waffles/")
        self.assertNotIn("www.", meta["link"])
        self.assertNotIn("link in bio", meta["description"].lower())
        self.assertIn("https://theslimfatty.com/homemade-waffles/", meta["description"])

        # Single-slide payload
        single_payload = build_pin_payload(
            board_id="111",
            slide_urls=["https://bucket.s3.us-west-1.amazonaws.com/pinterest/post_1/slide_1.jpg"],
            metadata=meta,
        )
        self.assertEqual(single_payload["media_source"]["source_type"], "image_url")
        self.assertEqual(single_payload["link"], "https://theslimfatty.com/homemade-waffles/")

        # Multi-slide carousel payload (2-5 slides)
        carousel_payload = build_pin_payload(
            board_id="111",
            slide_urls=[
                "https://bucket.s3.us-west-1.amazonaws.com/pinterest/post_1/slide_1.jpg",
                "https://bucket.s3.us-west-1.amazonaws.com/pinterest/post_1/slide_2.jpg",
            ],
            metadata=meta,
        )
        self.assertEqual(carousel_payload["media_source"]["source_type"], "multiple_image_urls")
        self.assertEqual(len(carousel_payload["media_source"]["items"]), 2)
        self.assertEqual(carousel_payload["media_source"]["items"][0]["link"], "https://theslimfatty.com/homemade-waffles/")

        # Board resolution: default board + optional category map override
        with patch.dict(os.environ, {"PINTEREST_BOARD_ID": "999", "PINTEREST_CATEGORY_BOARD_MAP": ""}, clear=False):
            self.assertEqual(resolve_board_id(post), "999")
        with patch.dict(
            os.environ,
            {
                "PINTEREST_BOARD_ID": "999",
                "PINTEREST_CATEGORY_BOARD_MAP": json.dumps({"breakfast": "777"}),
            },
            clear=False,
        ):
            self.assertEqual(resolve_board_id(post), "777")

    @patch("blog.services.pinterest.requests.post")
    @patch("blog.services.pinterest._upload_slide_to_s3")
    @patch("blog.services.pinterest._read_source_image_bytes")
    def test_dry_run_and_live_publish_command(self, mock_read, mock_upload, mock_post):
        from io import StringIO
        from django.core.management import call_command
        from blog.services.pinterest import publish_post_to_pinterest

        post = self._create_post("Crispy Waffles", "crispy-waffles", status=1)
        PostImage.objects.create(post=post, image="images/crispy-waffles-2.jpg", order=1)

        env = {
            "PINTEREST_BOARD_ID": "12345",
            "PINTEREST_ACCESS_TOKEN": "test-token",
            "PINTEREST_REFRESH_TOKEN": "",
            "PINTEREST_USE_SANDBOX": "FALSE",
        }

        # 1. Dry run makes zero S3 uploads, zero HTTP calls, and zero DB updates
        out = StringIO()
        with patch.dict(os.environ, env, clear=False):
            call_command("publish_next_pinterest", "--dry-run", stdout=out)
        self.assertIn("PINTEREST API V5 DRY RUN PREVIEW", out.getvalue())
        self.assertIn("https://theslimfatty.com/crispy-waffles/", out.getvalue())
        mock_read.assert_not_called()
        mock_upload.assert_not_called()
        mock_post.assert_not_called()
        post.refresh_from_db()
        self.assertIsNone(post.pinterest_posted_at)

        # 2. Live publish uploads 2 cropped slides, posts carousel to /v5/pins, and persists Pin ID
        mock_read.return_value = self._make_image_bytes(1500, 1000)
        mock_upload.side_effect = [
            "https://the-slim-fatty-bucket.s3.us-west-1.amazonaws.com/pinterest/post_1/slide_1_aaa.jpg",
            "https://the-slim-fatty-bucket.s3.us-west-1.amazonaws.com/pinterest/post_1/slide_2_bbb.jpg",
        ]
        mock_resp = MagicMock()
        mock_resp.status_code = 201
        mock_resp.json.return_value = {"id": "1063342162099999999"}
        mock_post.return_value = mock_resp

        out_live = StringIO()
        with patch.dict(os.environ, env, clear=False):
            call_command("publish_next_pinterest", stdout=out_live)

        self.assertEqual(mock_upload.call_count, 2)
        self.assertEqual(mock_post.call_count, 1)
        call_url = mock_post.call_args[0][0]
        call_json = mock_post.call_args[1]["json"]
        self.assertEqual(call_url, "https://api.pinterest.com/v5/pins")
        self.assertEqual(call_json["board_id"], "12345")
        self.assertEqual(call_json["media_source"]["source_type"], "multiple_image_urls")
        self.assertEqual(len(call_json["media_source"]["items"]), 2)

        post.refresh_from_db()
        self.assertIsNotNone(post.pinterest_posted_at)
        self.assertEqual(post.pinterest_pin_id, "1063342162099999999")

        # 3. Duplicate guard refuses re-pinning
        with patch.dict(os.environ, env, clear=False):
            with self.assertRaises(ValueError):
                publish_post_to_pinterest(post, dry_run=False)

    @patch("blog.services.pinterest.requests.post")
    def test_oauth_refresh_token_exchange(self, mock_post):
        from blog.services.pinterest import get_pinterest_access_token

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"access_token": "fresh-access-token"}
        mock_post.return_value = mock_resp

        with patch.dict(
            os.environ,
            {
                "PINTEREST_APP_ID": "app123",
                "PINTEREST_APP_SECRET": "sec456",
                "PINTEREST_REFRESH_TOKEN": "ref789",
            },
            clear=False,
        ):
            token = get_pinterest_access_token()

        self.assertEqual(token, "fresh-access-token")
        self.assertEqual(mock_post.call_args[1]["auth"], ("app123", "sec456"))
        self.assertEqual(
            mock_post.call_args[1]["data"],
            {"grant_type": "refresh_token", "refresh_token": "ref789"},
        )


class SeasonalBadgeTests(TestCase):
    def test_get_seasonal_badge_path_boundaries(self):
        from datetime import date
        from blog.context_processors import get_seasonal_badge_path

        expected = [
            (date(2026, 3, 19), "seasonal/winter_snowflake.svg"),
            (date(2026, 3, 20), "seasonal/spring_seedling.svg"),
            (date(2026, 6, 20), "seasonal/spring_seedling.svg"),
            (date(2026, 6, 21), "seasonal/summer_sun.svg"),
            (date(2026, 9, 21), "seasonal/summer_sun.svg"),
            (date(2026, 9, 22), "seasonal/fall_maple_leaf.svg"),
            (date(2026, 12, 20), "seasonal/fall_maple_leaf.svg"),
            (date(2026, 12, 21), "seasonal/winter_snowflake.svg"),
            (date(2026, 12, 22), "seasonal/winter_snowflake.svg"),
        ]
        for day, path in expected:
            with self.subTest(day=day.isoformat()):
                self.assertEqual(get_seasonal_badge_path(day), path)

    def test_seasonal_badge_rendered_on_about_and_home(self):
        from datetime import date

        with patch("blog.context_processors.timezone.localdate", return_value=date(2026, 12, 22)):
            about_resp = self.client.get(reverse("about"))
            self.assertEqual(about_resp.status_code, 200)
            self.assertContains(about_resp, "seasonal/winter_snowflake.svg")
            self.assertNotContains(about_resp, "text-[#c86432]/85")

            home_resp = self.client.get(reverse("home"))
            self.assertEqual(home_resp.status_code, 200)
            self.assertContains(home_resp, "seasonal/winter_snowflake.svg")


class RelatedPostsTests(TestCase):
    def setUp(self):
        self.author = User.objects.create_user(
            username="related_author",
            email="related@example.com",
            password="test-password-123",
        )
        self.tag_matcha = Tag.objects.create(name="Matcha", slug="matcha")
        self.tag_mochi = Tag.objects.create(name="Mochi", slug="mochi")
        self.tag_savory = Tag.objects.create(name="Savory", slug="savory")

    def _create_post(self, title, slug, *, category="desserts", status=1, tags=None, rating_sum=0, rating_count=0, created_on=None):
        post = Post.objects.create(
            title=title,
            slug=slug,
            category=category,
            author=self.author,
            intro="<p>Delicious recipe intro.</p>",
            recipe="<p>Recipe steps.</p>",
            meta_description=f"{title} meta description.",
            status=status,
            image=f"images/{slug}.jpg",
            image_alt=f"{title} photo",
            rating_sum=rating_sum,
            rating_count=rating_count,
        )
        if tags:
            post.tags.set(tags)
        if created_on is not None:
            Post.objects.filter(pk=post.pk).update(created_on=created_on)
            post.refresh_from_db()
        return post

    def test_related_posts_prioritizes_category_and_tags_and_backfills_to_four(self):
        current = self._create_post(
            "Matcha Mochi Cake",
            "matcha-mochi-cake",
            category="desserts",
            tags=[self.tag_matcha, self.tag_mochi],
            created_on=datetime(2026, 5, 10, tzinfo=timezone.utc),
        )
        # Excluded: draft and scheduled even though same category & tags
        self._create_post(
            "Draft Matcha",
            "draft-matcha",
            category="desserts",
            status=0,
            tags=[self.tag_matcha, self.tag_mochi],
            created_on=datetime(2026, 6, 1, tzinfo=timezone.utc),
        )
        self._create_post(
            "Scheduled Matcha",
            "scheduled-matcha",
            category="desserts",
            status=2,
            tags=[self.tag_matcha, self.tag_mochi],
            created_on=datetime(2026, 6, 2, tzinfo=timezone.utc),
        )

        # Tier 1: same category + 2 shared tags
        p_cat_2tags = self._create_post(
            "Matcha Mochi Brownies",
            "matcha-mochi-brownies",
            category="desserts",
            tags=[self.tag_matcha, self.tag_mochi],
            rating_sum=14,
            rating_count=3,
            created_on=datetime(2026, 1, 1, tzinfo=timezone.utc),
        )
        # Tier 2: same category + 0 shared tags
        p_cat_only = self._create_post(
            "Classic Tiramisu",
            "classic-tiramisu",
            category="desserts",
            rating_sum=0,
            rating_count=0,
            created_on=datetime(2026, 2, 1, tzinfo=timezone.utc),
        )
        # Tier 3: different category + 1 shared tag
        p_tag_only = self._create_post(
            "Iced Matcha Latte",
            "iced-matcha-latte",
            category="drinks-coffee",
            tags=[self.tag_matcha],
            created_on=datetime(2026, 3, 1, tzinfo=timezone.utc),
        )
        # Tier 4 (backfill): unrelated, most recent should win over older
        p_backfill_old = self._create_post(
            "Garlic Noodles",
            "garlic-noodles",
            category="mains",
            tags=[self.tag_savory],
            created_on=datetime(2026, 4, 1, tzinfo=timezone.utc),
        )
        p_backfill_new = self._create_post(
            "Spicy Pork Bowls",
            "spicy-pork-bowls",
            category="mains",
            tags=[self.tag_savory],
            created_on=datetime(2026, 5, 1, tzinfo=timezone.utc),
        )

        resp = self.client.get(reverse("post_detail", args=[current.slug]))
        self.assertEqual(resp.status_code, 200)

        related = resp.context["related_posts"]
        self.assertEqual(len(related), 4)
        self.assertEqual(
            [p.pk for p in related],
            [p_cat_2tags.pk, p_cat_only.pk, p_tag_only.pk, p_backfill_new.pk],
        )
        self.assertNotIn(current.pk, [p.pk for p in related])
        self.assertNotIn(p_backfill_old.pk, [p.pk for p in related])

        # Verify template rendering: heading, placement after adjacent nav, lazy images, rating shown when > 0 and omitted when 0
        self.assertContains(resp, "YOU MIGHT ALSO CRAVE 🤤")
        html_body = resp.content.decode("utf-8")
        self.assertLess(
            html_body.index('aria-label="Adjacent recipes"'),
            html_body.index('id="related-recipes-heading"'),
        )
        self.assertContains(resp, 'loading="lazy"')
        self.assertContains(resp, "4.7 (3)")
        self.assertNotContains(resp, "0.0 (0)")

    def test_related_posts_no_n_plus_one_queries(self):
        current = self._create_post(
            "Base Recipe",
            "base-recipe",
            category="mains",
            tags=[self.tag_savory],
        )
        for i in range(6):
            self._create_post(
                f"Related Dish {i}",
                f"related-dish-{i}",
                category="mains",
                tags=[self.tag_savory],
                rating_sum=5 * (i % 2),
                rating_count=1 if i % 2 else 0,
            )

        with self.assertNumQueries(11):
            resp = self.client.get(reverse("post_detail", args=[current.slug]))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.context["related_posts"]), 4)

        # Adding more posts must not increase query count (O(1), no N+1)
        for i in range(6, 12):
            self._create_post(
                f"Related Dish {i}",
                f"related-dish-{i}",
                category="mains",
                tags=[self.tag_savory],
                rating_sum=4,
                rating_count=1,
            )
        with self.assertNumQueries(11):
            resp2 = self.client.get(reverse("post_detail", args=[current.slug]))
        self.assertEqual(resp2.status_code, 200)
        self.assertEqual(len(resp2.context["related_posts"]), 4)


class RecipeUxPolishTests(TestCase):
    def setUp(self):
        self.author = User.objects.create_user(
            username="ux_author",
            email="ux@example.com",
            password="test-password-123",
        )
        self.post = Post.objects.create(
            title="Brown Butter Banana Bread",
            slug="brown-butter-banana-bread",
            category="breads-pastries",
            author=self.author,
            intro="<p>Moist and nutty.</p>",
            recipe=(
                "<p><strong>INGREDIENTS</strong></p>"
                "<ul><li><strong>1 ½ cups</strong> all-purpose flour</li>"
                "<li>2-3 ripe bananas</li>"
                "<li>1 can (14 oz) sweetened condensed milk</li></ul>"
                "<p><strong>INSTRUCTIONS</strong></p>"
                "<ol><li>Preheat oven to 350°F.</li><li>Bake 55 minutes.</li></ol>"
            ),
            meta_description="Brown butter banana bread recipe.",
            status=1,
            image="images/banana-bread.jpg",
            image_alt="Sliced brown butter banana bread",
        )

    def test_post_detail_renders_recipe_tools_save_toggle_and_navbar_drawer(self):
        resp = self.client.get(reverse("post_detail", args=[self.post.slug]))
        self.assertEqual(resp.status_code, 200)

        # Scaling segmented controls + COPY + conditional RESET inside #recipe
        self.assertContains(resp, "recipeTools(")
        self.assertContains(resp, "½×")
        self.assertContains(resp, "1×")
        self.assertContains(resp, "2×")
        self.assertContains(resp, "3×")
        self.assertContains(resp, "copyIngredients()")
        self.assertContains(resp, "COPIED ✓")
        self.assertContains(resp, "checkedCount > 0")
        self.assertContains(resp, "resetChecks()")

        # Save / Saved toggle in top action bar
        self.assertContains(resp, 'id="save-recipe-toggle"')
        self.assertContains(resp, "$store.savedRecipes.toggle(")

        # Navbar bookmark icon + count badge (> 0) + slide-over drawer in base.html
        self.assertContains(resp, 'id="saved-recipes-open"')
        self.assertContains(resp, "$store.savedRecipes.count > 0")
        self.assertContains(resp, 'id="saved-recipes-drawer"')

        # Static JS assets included
        self.assertContains(resp, "js/saved-recipes.js")
        self.assertContains(resp, "js/recipe-tools.js")

    def test_home_page_renders_saved_recipes_navbar_icon_and_drawer(self):
        resp = self.client.get(reverse("home"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'id="saved-recipes-open"')
        self.assertContains(resp, 'id="saved-recipes-drawer"')
        self.assertContains(resp, "Looking kinda slim in here…")
        self.assertContains(resp, "BROWSE RECIPES")
        self.assertContains(resp, "js/saved-recipes.js")

    def test_sentient_donut_showcase_page_renders_all_states(self):
        resp = self.client.get(reverse("sentient_donut"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Meet Sentient Donut")
        self.assertContains(resp, "Original")
        self.assertContains(resp, "Empty Recipe Box")
        self.assertContains(resp, "Crashed &amp; Dizzy")
        self.assertContains(resp, 'id="ghost-donut-trace"')
        self.assertContains(resp, 'id="ghost-donut-404"')


class AuthorDetailViewTests(TestCase):
    def setUp(self):
        from blog.views import get_writer

        self.writer_username = get_writer()
        self.nicole_user = User.objects.create_user(
            username=self.writer_username,
            password="test-password-123",
        )
        # Keep legacy DB username "Lobot" to verify seamless mapping to Andy
        self.andy_user = User.objects.create_user(
            username="Lobot",
            password="test-password-123",
        )

        # Create 10 published posts for Nicole + 1 draft to test filtering and pagination
        self.nicole_posts = []
        for idx in range(1, 11):
            self.nicole_posts.append(
                Post.objects.create(
                    title=f"Nicole Recipe {idx}",
                    slug=f"nicole-recipe-{idx}",
                    category="desserts",
                    author=self.nicole_user,
                    intro="<p>Intro</p>",
                    recipe="<p>Recipe</p>",
                    meta_description=f"Nicole recipe {idx} description.",
                    status=1,
                    image=f"images/nicole-{idx}.jpg",
                )
            )
        self.nicole_draft = Post.objects.create(
            title="Nicole Secret Draft",
            slug="nicole-secret-draft",
            category="desserts",
            author=self.nicole_user,
            intro="<p>Draft</p>",
            recipe="<p>Draft</p>",
            meta_description="Draft description.",
            status=0,
            image="images/nicole-draft.jpg",
        )

        # Create 2 published posts for Andy + 1 draft
        self.andy_post_1 = Post.objects.create(
            title="Andy Smash Burger",
            slug="andy-smash-burger",
            category="mains",
            author=self.andy_user,
            intro="<p>Intro</p>",
            recipe="<p>Recipe</p>",
            meta_description="Andy smash burger description.",
            status=1,
            image="images/andy-1.jpg",
        )
        self.andy_post_2 = Post.objects.create(
            title="Andy Cold Brew",
            slug="andy-cold-brew",
            category="drinks-coffee",
            author=self.andy_user,
            intro="<p>Intro</p>",
            recipe="<p>Recipe</p>",
            meta_description="Andy cold brew description.",
            status=1,
            image="images/andy-2.jpg",
        )
        self.andy_draft = Post.objects.create(
            title="Andy Draft Dish",
            slug="andy-draft-dish",
            category="mains",
            author=self.andy_user,
            intro="<p>Draft</p>",
            recipe="<p>Draft</p>",
            meta_description="Andy draft description.",
            status=0,
            image="images/andy-draft.jpg",
        )

    def test_nicole_author_page_filters_counts_orders_and_paginates(self):
        url = reverse("author_detail", args=["nicole"])
        self.assertEqual(url, "/author/nicole/")

        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context["author_name"], "Nicole")
        self.assertEqual(resp.context["author_slug"], "nicole")
        self.assertEqual(resp.context["recipe_count"], 10)
        self.assertTrue(resp.context["is_paginated"])
        self.assertEqual(len(resp.context["page_obj"]), 8)

        # Newest-first ordering & excludes Andy and drafts
        page1_titles = [p.title for p in resp.context["page_obj"]]
        self.assertEqual(page1_titles[0], "Nicole Recipe 10")
        self.assertEqual(page1_titles[-1], "Nicole Recipe 3")
        self.assertNotContains(resp, "Nicole Secret Draft")
        self.assertNotContains(resp, "Andy Smash Burger")

        # Editorial header elements
        self.assertContains(resp, "Author")
        self.assertNotContains(resp, "About Us")
        self.assertContains(resp, "10 recipes")
        self.assertContains(resp, reverse("author_detail", args=["andy"]))
        self.assertContains(resp, "View Andy's recipes")

        # Page 2 has remaining 2 posts and Previous links back to /author/nicole/
        resp_p2 = self.client.get(f"{url}?page=2")
        self.assertEqual(resp_p2.status_code, 200)
        page2_titles = [p.title for p in resp_p2.context["page_obj"]]
        self.assertEqual(page2_titles, ["Nicole Recipe 2", "Nicole Recipe 1"])
        self.assertContains(resp_p2, f'href="{url}">Previous</a>')

    def test_andy_author_page_filters_and_counts(self):
        url = reverse("author_detail", args=["andy"])
        self.assertEqual(url, "/author/andy/")

        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context["author_name"], "Andy")
        self.assertEqual(resp.context["recipe_count"], 2)
        self.assertFalse(resp.context["is_paginated"])

        titles = [p.title for p in resp.context["page_obj"]]
        self.assertEqual(titles, ["Andy Cold Brew", "Andy Smash Burger"])
        self.assertNotContains(resp, "Andy Draft Dish")
        self.assertNotContains(resp, "Nicole Recipe 10")
        self.assertContains(resp, "Author")
        self.assertContains(resp, "2 recipes")
        self.assertContains(resp, reverse("author_detail", args=["nicole"]))
        self.assertContains(resp, "View Nicole's recipes")

    def test_legacy_author_slugs_redirect_301_and_invalid_returns_404(self):
        self.assertEqual(self.client.get("/author/Nicole/").status_code, 200)
        self.assertEqual(self.client.get("/author/ANDY/").status_code, 200)

        for old_path, target_path in [
            ("/author/kitty/", "/author/nicole/"),
            ("/author/Kitty/", "/author/nicole/"),
            ("/author/lobot/", "/author/andy/"),
            ("/author/LOBOT/", "/author/andy/"),
        ]:
            resp = self.client.get(old_path)
            self.assertEqual(resp.status_code, 301)
            self.assertEqual(resp["Location"], target_path)

        self.assertEqual(self.client.get("/author/nobody/").status_code, 404)

    def test_author_bylines_and_json_ld_use_real_names_everywhere(self):
        nicole_url = reverse("author_detail", args=["nicole"])
        andy_url = reverse("author_detail", args=["andy"])

        home_resp = self.client.get(reverse("home"))
        self.assertEqual(home_resp.status_code, 200)
        self.assertContains(home_resp, f'href="{nicole_url}"')
        self.assertContains(home_resp, f'href="{andy_url}"')
        self.assertContains(home_resp, ">Nicole</a>")
        self.assertContains(home_resp, ">Andy</a>")
        self.assertNotContains(home_resp, "Kitty")
        self.assertNotContains(home_resp, "Lobot")

        nicole_post_resp = self.client.get(
            reverse("post_detail", args=[self.nicole_posts[-1].slug])
        )
        self.assertEqual(nicole_post_resp.status_code, 200)
        self.assertContains(nicole_post_resp, f'href="{nicole_url}"')
        self.assertContains(nicole_post_resp, '"@type": "Person"')
        self.assertContains(nicole_post_resp, '"name": "Nicole"')
        self.assertContains(nicole_post_resp, f'{nicole_url}"')

        andy_post_resp = self.client.get(
            reverse("post_detail", args=[self.andy_post_1.slug])
        )
        self.assertEqual(andy_post_resp.status_code, 200)
        self.assertContains(andy_post_resp, f'href="{andy_url}"')
        self.assertContains(andy_post_resp, '"@type": "Person"')
        self.assertContains(andy_post_resp, '"name": "Andy"')
        self.assertContains(andy_post_resp, f'{andy_url}"')
        self.assertNotContains(andy_post_resp, "Lobot")

    def test_about_page_uses_real_names_and_does_not_link_prose_mentions(self):
        about_resp = self.client.get(reverse("about"))
        self.assertEqual(about_resp.status_code, 200)
        self.assertContains(about_resp, "Nicole 👩🏻‍🍳 & Andy 👨🏻‍💻")
        self.assertContains(about_resp, "~👩🏻‍🍳")
        self.assertContains(about_resp, "~👨🏻‍💻")
        self.assertNotContains(about_resp, "Kitty")
        self.assertNotContains(about_resp, "Lobot")
        self.assertNotContains(about_resp, reverse("author_detail", args=["nicole"]))
        self.assertNotContains(about_resp, reverse("author_detail", args=["andy"]))

    def test_search_page_uses_unified_recipe_cards_with_clickable_authors(self):
        nicole_url = reverse("author_detail", args=["nicole"])
        andy_url = reverse("author_detail", args=["andy"])

        resp = self.client.get(reverse("search"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, f'href="{nicole_url}"')
        self.assertContains(resp, f'href="{andy_url}"')
        self.assertContains(resp, ">Nicole</a>")
        self.assertContains(resp, ">Andy</a>")
        self.assertContains(resp, "12 recipes")
        self.assertNotContains(resp, "Kitty")
        self.assertNotContains(resp, "Lobot")


class RecipeSearchCleanTextTests(TestCase):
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

        self.author = User.objects.create_user(
            username="nicole",
            email="nicole-search@example.com",
            password="test-password-123",
        )

    def _create_post(self, title, slug, **kwargs):
        defaults = {
            "author": self.author,
            "category": "mains",
            "intro": "<p>Simple intro.</p>",
            "recipe": "<p>Simple recipe steps.</p>",
            "meta_description": f"Meta for {title}",
            "status": 1,
            "image": _make_test_image(f"{slug}.png"),
        }
        defaults.update(kwargs)
        return Post.objects.create(title=title, slug=slug, **defaults)

    def test_search_and_autocomplete_exclude_intro_and_html_markup_and_entities(self):
        # Intro-only mention should NEVER match
        self._create_post(
            "Plain Roast Chicken",
            "plain-roast-chicken",
            intro='<p>Inspired by <a href="https://amazon.com/ref=search_asin_title">cardamom</a> spice.</p>',
            recipe="<p>Roast chicken with salt and pepper.</p>",
        )
        # Recipe with HTML link attributes and HTML entities (&amp;, &nbsp;, &#39;)
        pot_post = self._create_post(
            "Braised Beef Stew",
            "braised-beef-stew",
            recipe=(
                '<p>Cook in a <a href="https://www.amazon.com/dp/B001?ref=search_asin_title">'
                "dutch oven</a> with salt&nbsp;and&amp;pepper&#39;s best broth.</p>"
            ),
        )

        # 1. Intro-only term must not match search or autocomplete
        for query in ("cardamom", "asin", "amazon", "amp", "nbsp"):
            resp = self.client.get(reverse("search"), {"q": query})
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(list(resp.context["object_list"]), [], msg=f"Search unexpectedly matched {query!r}")

            ac_resp = self.client.get(reverse("search_autocomplete"), {"q": query})
            self.assertEqual(ac_resp.status_code, 200)
            payload = ac_resp.json()
            self.assertEqual(payload["results"], [], msg=f"Autocomplete unexpectedly matched {query!r}")
            self.assertEqual(payload["total_count"], 0)

        # 2. Visible plain text inside recipe still matches
        resp = self.client.get(reverse("search"), {"q": "dutch oven"})
        self.assertEqual([p.pk for p in resp.context["object_list"]], [pot_post.pk])

        ac_resp = self.client.get(reverse("search_autocomplete"), {"q": "dutch oven"})
        payload = ac_resp.json()
        self.assertEqual(payload["total_count"], 1)
        self.assertEqual([r["title"] for r in payload["results"]], [pot_post.title])

    def test_search_priority_deduplication_and_autocomplete_limit(self):
        tag_a = Tag.objects.create(name="saffron", slug="saffron")
        tag_b = Tag.objects.create(name="saffron rice", slug="saffron-rice")

        recipe_match = self._create_post(
            "Steamed Basmati",
            "steamed-basmati",
            category="sides-salads",
            recipe="<p>Bloom saffron threads in warm water.</p>",
        )
        tag_match = self._create_post(
            "Persian Tahdig",
            "persian-tahdig",
            category="sides-salads",
            recipe="<p>Crispy golden rice crust.</p>",
        )
        tag_match.tags.add(tag_a, tag_b)  # Matches two tags -> must still deduplicate to 1 row
        title_match = self._create_post(
            "Saffron Chicken",
            "saffron-chicken",
            category="mains",
            recipe="<p>Marinate chicken thighs.</p>",
        )

        resp = self.client.get(reverse("search"), {"q": "saffron"})
        self.assertEqual(
            [p.pk for p in resp.context["object_list"]],
            [title_match.pk, tag_match.pk, recipe_match.pk],
        )

        ac_resp = self.client.get(reverse("search_autocomplete"), {"q": "saffron"})
        payload = ac_resp.json()
        self.assertEqual(payload["total_count"], 3)
        self.assertEqual(
            [r["title"] for r in payload["results"]],
            [title_match.title, tag_match.title, recipe_match.title],
        )

        # Autocomplete caps results at 12 while returning full deduplicated total_count
        for i in range(13):
            self._create_post(
                f"Garlic Dish {i}",
                f"garlic-dish-{i}",
                recipe="<p>Lots of garlic cloves.</p>",
            )
        cap_resp = self.client.get(reverse("search_autocomplete"), {"q": "garlic"})
        cap_payload = cap_resp.json()
        self.assertEqual(cap_payload["total_count"], 13)
        self.assertEqual(len(cap_payload["results"]), 12)

    def test_search_whole_word_and_plural_matching(self):
        funfetti = self._create_post(
            "Funfetti Cake",
            "funfetti-cake",
            category="desserts",
            recipe="<p>Bake two sponge layers and frost with vanilla buttercream.</p>",
        )
        recipe_cakes = self._create_post(
            "Vanilla Frosting",
            "vanilla-frosting",
            category="desserts",
            recipe="<p>Spread generously over cooled cakes before slicing.</p>",
        )
        self._create_post(
            "Sourdough Discard Pancakes",
            "sourdough-discard-pancakes",
            category="breakfast",
            recipe="<p>Cook pancakes on a hot griddle until golden.</p>",
        )
        self._create_post(
            "Springtime Chocolate Cupcakes",
            "springtime-chocolate-cupcakes",
            category="desserts",
            recipe="<p>Divide batter into lined cupcake tins.</p>",
        )

        for query in ("cake", "cakes"):
            resp = self.client.get(reverse("search"), {"q": query})
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(
                [p.pk for p in resp.context["object_list"]],
                [funfetti.pk, recipe_cakes.pk],
                msg=f"Unexpected SearchView matches for {query!r}",
            )

            ac_resp = self.client.get(reverse("search_autocomplete"), {"q": query})
            self.assertEqual(ac_resp.status_code, 200)
            payload = ac_resp.json()
            self.assertEqual(payload["total_count"], 2)
            self.assertEqual(
                [r["title"] for r in payload["results"]],
                [funfetti.title, recipe_cakes.title],
                msg=f"Unexpected autocomplete matches for {query!r}",
            )
