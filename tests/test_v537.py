#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v5.37: the Info text describes today's app, concisely, in Greek and English."""
import datetime
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import core       # noqa: E402
import i18n       # noqa: E402
import ui_qt      # noqa: E402


class InfoTextContentTests(unittest.TestCase):
    """The rewritten INFO_TEXT is short, Greek-sourced and free of mojibake."""

    def test_text_fills_the_box(self):
        # Owner decision: the Info text must fill the big box, not sit in a
        # corner — a full, catchy text instead of a short summary.
        lines = [line for line in core.INFO_TEXT if line.strip()]
        self.assertGreaterEqual(len(lines), 11)
        self.assertLessEqual(len(lines), 14)

    def test_version_line_has_placeholder(self):
        self.assertIn("{version}", core.INFO_TEXT[0])
        self.assertIn("Desktop Switch", core.INFO_TEXT[0])

    def test_four_bullets_cover_today_s_features(self):
        bullets = [line for line in core.INFO_TEXT if line.startswith("•")]
        self.assertEqual(len(bullets), 6)
        joined = "\n".join(bullets)
        for keyword in ("εικονίδια", "Κουτιά", "Fences", "Ταπετσαρία",
                        "Κοινόχρηστα", "Ασφάλεια"):
            self.assertIn(keyword, joined)

    def test_no_copyright_or_mail_lines_in_info_text(self):
        # Owner decision: copyright lives in the About heading and the mail
        # address lives in the mail form, not repeated in the body text.
        self.assertEqual(
            core.INFO_TEXT[-1],
            "Όλα τοπικά, χωρίς internet, χωρίς λογαριασμούς, χωρίς διαφημίσεις.")
        self.assertNotIn(core.COPYRIGHT, core.INFO_TEXT)
        self.assertNotIn("Ερωτήσεις: {mail}", core.INFO_TEXT)
        self.assertNotIn(core.MAIL_TO, "\n".join(core.INFO_TEXT))

    def test_no_mojibake_in_source_text(self):
        text = "\n".join(core.INFO_TEXT)
        for bad in ("???", "Ξ“", "ΞΌ", "Οƒ", chr(0xFFFD)):
            self.assertNotIn(bad, text)

    def test_old_english_only_lines_are_gone(self):
        text = "\n".join(core.INFO_TEXT)
        for old in ("1. A different set of icons", "4. Safety.",
                    "5. If a screen disappears.", "Questions: "):
            self.assertNotIn(old, text)

    def test_dead_default_mail_text_constant_removed(self):
        self.assertFalse(hasattr(core, "DEFAULT_MAIL_TEXT"))


class FreshInstallLanguageTests(unittest.TestCase):
    def test_default_language_is_english(self):
        self.assertEqual(i18n.DEFAULT_LANGUAGE, "en")
        self.assertEqual(core._clean_config({}).get("language"), "en")

    def test_existing_greek_setting_is_preserved(self):
        self.assertEqual(core._clean_config({"language": "el"}).get("language"), "el")


class InfoTextRenderingTests(unittest.TestCase):
    def setUp(self):
        i18n.set_language("el")

    def tearDown(self):
        i18n.set_language(i18n.DEFAULT_LANGUAGE)

    def test_greek_rendering_fills_version_and_mail(self):
        text = ui_qt.info_text()
        self.assertIn("Desktop Switch " + core.APP_VERSION, text)
        self.assertNotIn(core.MAIL_TO, text)
        self.assertIn("Τα Windows σου δίνουν", text)
        self.assertIn("Όλα τοπικά, χωρίς internet, χωρίς λογαριασμούς, χωρίς διαφημίσεις.", text)

    def test_english_rendering_translates_the_bullets(self):
        i18n.set_language("en")
        text = ui_qt.info_text()
        self.assertIn("Desktop Switch " + core.APP_VERSION
                      + " — your desktop, the way it should be!", text)
        self.assertIn("Fences-style boxes", text)
        self.assertIn("Safety first", text)
        self.assertIn("no accounts, no ads", text)
        self.assertNotIn(core.MAIL_TO, text)
        # no Greek body line leaks through untranslated in English mode
        self.assertNotIn("Τα Windows σου δίνουν", text)
        self.assertNotIn("Ασφάλεια πρώτα", text)

    def test_both_display_sites_use_the_translated_builder(self):
        import inspect
        page_src = inspect.getsource(ui_qt.App.build_info_page)
        dialog_src = inspect.getsource(ui_qt.App.show_info)
        self.assertIn("info_text()", page_src)
        self.assertIn("info_text()", dialog_src)
        self.assertNotIn("join(INFO_TEXT)", page_src)
        self.assertNotIn("join(INFO_TEXT)", dialog_src)


class MailFormTests(unittest.TestCase):
    """The Info page opens an internal mail form with preset categories."""

    def test_info_button_opens_the_form(self):
        import inspect
        page_src = inspect.getsource(ui_qt.App.build_info_page)
        self.assertIn("show_mail_form", page_src)
        self.assertNotIn("clicked.connect(self.open_mail)", page_src)

    def test_form_exists_with_categories(self):
        self.assertTrue(hasattr(ui_qt.App, "show_mail_form"))
        self.assertEqual(len(ui_qt.MAIL_CATEGORIES), 4)
        for name in ui_qt.MAIL_CATEGORIES:
            self.assertIn(name, i18n.STRINGS)

    def test_form_sends_internally_with_sender_email(self):
        # Owner decision after review: no mailto/Chrome dead end — the form
        # asks for the sender's own email and posts to the form endpoint.
        import inspect
        src = inspect.getsource(ui_qt.App.show_mail_form)
        self.assertIn("Το email σου", src)
        self.assertIn("MAIL_FORM_ENDPOINT", src)
        self.assertIn("urlopen", src)
        self.assertIn("User-Agent", src)
        self.assertIn('"success")', src)
        self.assertTrue(ui_qt.MAIL_FORM_ENDPOINT.startswith(
            "https://formsubmit.co/ajax/" + core.MAIL_TO))


class TrialTests(unittest.TestCase):
    """Store trial: 14 days, packaged builds only (owner-approved plan)."""

    def test_trial_days_and_math(self):
        self.assertEqual(core.TRIAL_DAYS, 14)
        start = datetime.date(2026, 12, 14)
        self.assertEqual(core.trial_status(start.isoformat(), start), (14, False))
        self.assertEqual(core.trial_status(start.isoformat(),
                                           start + datetime.timedelta(days=13)),
                         (1, False))
        self.assertEqual(core.trial_status(start.isoformat(),
                                           start + datetime.timedelta(days=14)),
                         (0, True))
        self.assertEqual(core.trial_status("not-a-date", start), (14, False))

    def test_trial_start_preserved_by_clean_config(self):
        config = core._clean_config({"trial_start": "2026-12-14",
                                     "mail_sender_email": "a@b.gr"})
        self.assertEqual(config["trial_start"], "2026-12-14")
        self.assertEqual(config["mail_sender_email"], "a@b.gr")

    def test_source_builds_have_no_trial(self):
        self.assertFalse(core._is_frozen())
        config = {}
        days, expired = core.ensure_trial_started(config)
        self.assertIsNone(days)
        self.assertFalse(expired)
        self.assertNotIn("trial_start", config)

    def test_main_checks_trial_when_frozen(self):
        import inspect
        src = inspect.getsource(ui_qt.main)
        self.assertIn("ensure_trial_started", src)
        self.assertIn("trial_expired", src)
        self.assertIn("Microsoft Store", src)


class PresetTests(unittest.TestCase):
    """One-click starters fill only empty desktops; existing setups survive."""

    def test_shortcut_classification(self):
        self.assertEqual(core.preset_for_name("Microsoft Word.lnk"), "work")
        self.assertEqual(core.preset_for_name("Spotify.lnk"), "personal")
        self.assertEqual(core.preset_for_name("Steam.lnk"), "gaming")
        self.assertIsNone(core.preset_for_name("Desktop.ini"))

    def test_plan_marks_desktops_that_already_have_settings(self):
        config = {"profiles": {"d2": ["old.lnk"]}, "groups": {}}
        guids = ["d1", "d2", "d3"]
        names = ["Word.lnk", "Spotify.lnk", "Steam.lnk"]
        plan = core.preset_plan(config, guids, names)
        self.assertEqual([row["kind"] for row in plan],
                         list(core.PRESET_KINDS))
        self.assertFalse(plan[0]["has_data"])
        self.assertTrue(plan[1]["has_data"])
        self.assertFalse(plan[2]["has_data"])
        self.assertEqual(plan[0]["names"], ["Word.lnk"])
        self.assertEqual(plan[1]["names"], ["Spotify.lnk"])
        self.assertEqual(plan[2]["names"], ["Steam.lnk"])
        # Pure function: the caller's config is never touched.
        self.assertEqual(config, {"profiles": {"d2": ["old.lnk"]}, "groups": {}})

    def test_apply_preset_guards_existing_desktop(self):
        import inspect
        src = inspect.getsource(ui_qt.App.apply_preset)
        self.assertIn("already have", src)
        self.assertIn("preset_for_name", src)
        self.assertIn("askyesno", src)
        self.assertIn("copy2", src)

    def test_preset_buttons_and_translations(self):
        import inspect
        src = inspect.getsource(ui_qt.App.build_desktops_page)
        self.assertIn("apply_preset", src)
        self.assertIn("PRESET_KINDS", src)
        for key in ("Εργασία", "Προσωπικά", "Gaming",
                    "Έτοιμο ξεκίνημα σε 10 δευτερόλεπτα"):
            self.assertIn(key, i18n.STRINGS)


if __name__ == "__main__":
    unittest.main()
