#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Small, dependency-free Greek/English UI translator for Desktop Switch.

Greek is the source language and the default.  English translations are kept
next to the Greek strings so the Qt code can stay readable and the same
widget tree can be rebuilt instantly when the user changes language.
"""
from __future__ import annotations

LANGUAGES = ("el", "en")
DEFAULT_LANGUAGE = "en"

STRINGS = {
    "Όλα τα εικονίδια": "All icons",
    "Κάθε συντόμευση σε αυτόν τον υπολογιστή": "Every shortcut on this computer",
    "Επιφάνεια": "Desktop",
    "Εικονίδια στην επιφάνεια που επεξεργάζεσαι": "Icons on the desktop you are editing",
    "Αναζήτηση εικονιδίων…": "Search icons…",
    "Μόνο μη τοποθετημένα": "Unplaced only",
    "Δείξε μόνο εικονίδια που δεν έχουν τοποθετηθεί σε επιφάνεια, στα Κοινόχρηστα ή σε κουτί":
        "Show only icons that are not placed on a desktop, in Shared, or in a box",
    "Σε πολλαπλές επιφάνειες": "On multiple desktops",
    "Δείξε μόνο εικονίδια που υπάρχουν σε δύο ή περισσότερες επιφάνειες (τα Κοινόχρηστα δεν μετρούν)":
        "Show only icons that exist on two or more desktops (Shared does not count)",
    "Μόνο μη τοποθετημένα (%d)": "Unplaced only (%d)",
    "Σε πολλαπλές επιφάνειες (%d)": "On multiple desktops (%d)",
    "Ειδικά εικονίδια · Ο υπολογιστής μου, Κάδος, Δίκτυο, Πίνακας ελέγχου":
        "Special icons · This PC, Recycle Bin, Network, Control Panel",
    "Τα εικονίδιά σου": "Your icons",
    "Μη τοποθετημένα — ποτέ σε επιφάνεια, Κοινόχρηστα ή κουτί":
        "Unplaced — never on a desktop, in Shared, or in a box",
    "Σε περισσότερες από μία επιφάνειες": "On more than one desktop",
    "Αποτελέσματα αναζήτησης": "Search results",
    "Δεν βρέθηκαν εικονίδια.": "No icons found.",
    "Δεν υπάρχει κάτι εδώ ακόμη.": "Nothing here yet.",
    "Κοινόχρηστα · εμφανίζονται παντού (%d)": "Shared · visible everywhere (%d)",
    "Κοινόχρηστα": "Shared",
    "Σύρε εδώ εικονίδια από τα αριστερά για να φαίνονται παντού":
        "Drag icons here from the left to make them visible everywhere",
    "Δεν υπάρχουν ακόμη εικονίδια σε αυτή την επιφάνεια — πρόσθεσε από τα αριστερά ή δημιούργησε κουτί.":
        "There are no icons on this desktop yet — add from the left or create a box.",
    "Κουτιά · πάτησε για φίλτρο:": "Boxes · click to filter:",
    "+ κουτί": "+ box",
    "Άνοιγμα": "Open",
    "Απόκρυψη από την επιφάνεια": "Hide from desktop",
    "Εμφάνιση στην επιφάνεια": "Show on desktop",
    "Αφαίρεση από ": "Remove from ",
    "Εμφάνιση παντού (Κοινόχρηστα)": "Show everywhere (Shared)",
    "Μετονομασία / χρώμα…": "Rename / colour…",
    "Διαγραφή κουτιού (τα εικονίδια επιστρέφουν στην επιφάνεια)":
        "Delete box (icons return to the desktop)",
    "Τοπικά · εκτός σύνδεσης · v": "Local · offline · v",
    "●  Εκκίνηση…": "●  Starting…",
    "Αλλαγή θέματος": "Change theme",
    "Μεγιστοποίηση / επαναφορά": "Maximize / restore",
    "Πληροφορίες": "Info",
    "Έκδοση ": "Version ",
    "Ο χώρος σου, όπως τον θες — τίποτα δεν φεύγει από το μηχάνημά σου.":
        "Your space, your way — nothing leaves your machine.",
    "Χώρος εργασίας": "Workspace",
    "Επισκόπηση": "Overview",
    "Εικονίδια": "Icons",
    "Εικονίδια και επιφάνειες": "Icons and desktops",
    "Κουτιά": "Boxes",
    "Δημιουργία και διαχείριση κουτιών": "Create and manage boxes",
    "Ορατά σε κάθε επιφάνεια": "Visible on every desktop",
    "Εμφάνιση": "Appearance",
    "Ταπετσαρία": "Wallpaper",
    "Διαφορετική εικόνα ανά οθόνη": "Different image per monitor",
    "Ρυθμίσεις": "Settings",
    "Συμπεριφορά και θέμα": "Behavior and theme",
    "Οδηγός και υποστήριξη": "Guide and support",
    "Κάθε εικονική επιφάνεια κρατά τα δικά της εικονίδια. ":
        "Each virtual desktop keeps its own icons. ",
    "Τίποτα δεν διαγράφεται — όλα μένουν τοπικά.": "Nothing is deleted — everything stays local.",
    "●  Τοπικά · εκτός σύνδεσης": "●  Local · offline",
    "Χώρος εργασίας / Επισκόπηση": "Workspace / Overview",
    "↻  Ανανέωση": "↻  Refresh",
    "Ξαναδιαβάζει τις λίστες από τα τοπικά αρχεία": "Re-reads the lists from local files",
    "▣  Κουτιά": "▣  Boxes",
    "+  Νέο κουτί": "+  New box",
    "Εκκίνηση…": "Starting…",
    "Αντίγραφα": "Duplicates",
    "Χώρος εργασίας / ": "Workspace / ",
    "Δημιούργησε κουτιά, γέμισέ τα με εικονίδια και μεταφέρε τα ανάμεσα στις επιφάνειες":
        "Create boxes, fill them with icons, and move them between desktops",
    "Δεν βρέθηκαν εικονικές επιφάνειες. Απαιτείται Windows 11.":
        "No virtual desktops found. Windows 11 is required.",
    "ΕΝΕΡΓΗ": "ACTIVE",
    "ΕΠΕΞΕΡΓΑΣΙΑ": "EDITING",
    "εικονίδια": "icons",
    "κουτιά": "boxes",
    "Προσθήκη συντόμευσης…": "Add shortcut…",
    "Από το μενού Έναρξης…": "From the Start menu…",
    "Χρήση όλων των εικονιδίων": "Use all icons",
    "Εμφάνιση ΜΟΝΟ των εικονιδίων αυτής της επιφάνειας": "Show ONLY this desktop's icons",
    "Κουτί:": "Box:",
    "Μετονομασία / χρώμα": "Rename / colour",
    "Διαγραφή": "Delete",
    "Προσθήκη εικονιδίου…": "Add icon…",
    "Εικονίδια Windows…": "Windows icons…",
    "Μεταφορά σε…": "Move to…",
    "Αντιγραφή σε…": "Copy to…",
    "Αυτές οι συντομεύσεις μένουν ορατές σε κάθε εικονική επιφάνεια":
        "These shortcuts stay visible on every virtual desktop",
    "Μεταφορά επιλεγμένων στην τρέχουσα επιφάνεια": "Move selected to current desktop",
    "Ανανέωση": "Refresh",
    "Συμπεριφορά του προγράμματος — οι αλλαγές αποθηκεύονται αμέσως":
        "App behavior — changes are saved immediately",
    "Χρωματικό θέμα αυτού του παραθύρου": "Colour theme for this window",
    "Σκοτεινό — Fluent": "Dark — Fluent",
    "Φωτεινό — ημέρα": "Light — day",
    "Ναυτικό — μπλε, βιολετί, πετρέλαιο": "Navy — blue, violet, teal",
    "Fluent — παστέλ Windows 11": "Fluent — Windows 11 pastel",
    "Συμπεριφορά": "Behavior",
    "Απόκρυψη Κάδου από την επιφάνεια": "Hide Recycle Bin from desktop",
    "Εμφάνιση κουτιών αντί για τα συνηθισμένα εικονίδια": "Show boxes instead of regular icons",
    "Απόκρυψη συνηθισμένων εικονιδίων (μένουν μόνο τα κουτιά)":
        "Hide regular icons (keep only boxes)",
    "Αυτόματη αλλαγή εικονιδίων με την αλλαγή επιφάνειας":
        "Switch icons automatically when changing desktops",
    "Εκκίνηση με τα Windows (μόνο εικονίδιο στην περιοχή ειδοποιήσεων)":
        "Start with Windows (notification area icon only)",
    "Αρχεία ρυθμίσεων": "Settings files",
    "Κράτα ένα αντίγραφο των πάντων και επανέφερέ το αργότερα":
        "Keep a backup of everything and restore it later",
    "Αποθήκευση σε αρχείο…": "Save to file…",
    "Φόρτωση από αρχείο…": "Load from file…",
    "Ανανέωση λιστών": "Refresh lists",
    "Έξοδος": "Exit",
    "Έξοδος από το Desktop Switch": "Exit Desktop Switch",
    "Γλώσσα": "Language",
    "Γλώσσα του περιβάλλοντος": "Interface language",
    "Ελληνικά": "Greek",
    "Η αλλαγή γλώσσας εφαρμόζεται αμέσως.": "The language change is applied immediately.",
    "Μία εικόνα ανά οθόνη, ξεχωριστά για κάθε εικονική επιφάνεια αν θέλεις":
        "One image per monitor, separately for each virtual desktop if you want",
    "Επεξεργαστής": "Processor",
    "Το Desktop Switch εφαρμόζει τις εικόνες στην εκκίνηση και στην αλλαγή επιφάνειας":
        "Desktop Switch applies images at startup and when desktops change",
    "Διαχείριση ταπετσαριών από το Desktop Switch": "Manage wallpapers with Desktop Switch",
    "Στυλ:": "Style:",
    "Διαφορετική ταπετσαρία ανά εικονική επιφάνεια": "Different wallpaper per virtual desktop",
    "Αλλαγές για:": "Make changes for:",
    "Ανανέωση εικόνων από URL κατά την εκκίνηση": "Refresh images from URL at startup",
    "Κανονικά χρησιμοποιείται η τοπική κρυφή μνήμη, για γρήγορη εκκίνηση.":
        "The local cache is normally used for fast startup.",
    "Ενεργή η παρουσίαση των Windows — τα Windows μπορεί να αντικαταστήσουν τις εικόνες.":
        "Windows slideshow is active — Windows may replace the images.",
    "Εφαρμογή τώρα": "Apply now",
    "Καθαρισμός αχρησιμοποίητων εικόνων": "Clean up unused images",
    "Χρήσιμο αν έχεις περισσότερες από μία οθόνες. ": "Useful if you have more than one monitor. ",
    "Εντοπίστηκαν": "Detected",
    "οθόνες.": "monitors.",
    "Η διαχείριση ταπετσαριών δεν είναι διαθέσιμη σε αυτό το σύστημα.":
        "Wallpaper management is not available on this system.",
    "Όλες οι εικονικές επιφάνειες": "All virtual desktops",
    " (τρέχουσα)": " (current)",
    "όλες τις εικονικές επιφάνειες": "all virtual desktops",
    " (αυτή η επιφάνεια)": " (this desktop)",
    "Επεξεργασία ταπετσαριών για ": "Editing wallpapers for ",
    " Θα εφαρμοστούν όταν μεταβείς σε αυτή την επιφάνεια.":
        " They will be applied when you switch to this desktop.",
    "Δεν βρέθηκαν οθόνες. Σύνδεσε μια οθόνη ή επίλεξε αρχείο παρακάτω.":
        "No monitors found. Connect a monitor or choose a file below.",
    "Χωρίς εικόνα": "No image",
    "Επιλογή αρχείου…": "Choose file…",
    "Καθαρισμός": "Clear",
    "Λήψη": "Download",
    "Ανανέωση από URL": "Refresh from URL",
    "Η διαχείριση ταπετσαριών είναι ανενεργή.": "Wallpaper management is disabled.",
    "Η διαχείριση ταπετσαριών δεν είναι διαθέσιμη.": "Wallpaper management is not available.",
    "Ο καθαρισμός απέτυχε: ": "Cleanup failed: ",
    "Αφαιρέθηκαν": "Removed",
    "αχρησιμοποίητες εικόνες.": "unused images.",
    "Αποθηκεύτηκε για ": "Saved for ",
    ". Θα εφαρμοστεί όταν μεταβείς σε αυτή την επιφάνεια.":
        ". It will be applied when you switch to this desktop.",
    "Σχετικά με το Desktop Switch": "About Desktop Switch",
    "Γράψε στον δημιουργό": "Email the author",
    "Στείλε μήνυμα στον δημιουργό": "Send a message to the author",
    "Συμπλήρωσε το όνομα και το email σου, διάλεξε κατηγορία και πάτα Αποστολή. Το μήνυμα στέλνεται από εδώ και φτάνει στο email του δημιουργού — σου απαντά στο δικό σου email.":
        "Fill in your name and email, choose a category and press Send. The message is sent from here and reaches the author's email — he replies to your email.",
    "Κατηγορία": "Category",
    "Θέμα (προαιρετικό)": "Subject (optional)",
    "Μήνυμα": "Message",
    "Αποστολή": "Send",
    "Άκυρο": "Cancel",
    "Γράψε πρώτα το μήνυμα.": "Write your message first.",
    "Πρόβλημα / σφάλμα": "Problem / bug",
    "Πρόταση βελτίωσης": "Improvement suggestion",
    "Ερώτηση": "Question",
    "Άλλο": "Other",
    "Κατηγορία: ": "Category: ",
    "Όνομα (προαιρετικό)": "Name (optional)",
    "Το email σου": "Your email",
    "Γράψε ένα σωστό email, για να μπορώ να σου απαντήσω.":
        "Write a valid email, so I can reply to you.",
    "Αποστολή…": "Sending…",
    "Το μήνυμα στάλθηκε. Ευχαριστώ!": "Message sent. Thank you!",
    "Η δωρεάν δοκιμή 14 ημερών έληξε. Ευχαριστούμε που το δοκίμασες! Για να συνεχίσεις με όλες τις δυνατότητες, η αγορά είναι εφάπαξ 9,99 € στο Microsoft Store.": "Your free 14-day trial has ended. Thanks for trying it! To keep all features, the purchase is a one-time €9.99 in the Microsoft Store.",
    "Να ανοίξει η σελίδα αγοράς στο Microsoft Store;": "Open the purchase page in the Microsoft Store?",
    "Η αποστολή απέτυχε. ": "Sending failed. ",
    "Να ανοίξει το πρόγραμμα email σου με έτοιμο το μήνυμα;":
        "Open your mail program with the message ready?",
    "Αντίγραφα (%d)": "Duplicates (%d)",
    "Στην άκρη στο profiles\\_duplicates": "Set aside in profiles\\_duplicates",
    "Ένα δεύτερο εικονίδιο με το ίδιο όνομα μπήκε εδώ αντί να ":
        "A second icon with the same name was placed here instead of ",
    "γίνει «όνομα (2)».": "becoming \"name (2)\".",
    "Οριστική διαγραφή ": "Permanently delete ",
    " αρχείων;": " files?",
    "Δεν μπορεί να αναιρεθεί.": "This cannot be undone.",
    "Επαναφορά στην επιφάνεια": "Put back on desktop",
    "Άνοιγμα φακέλου": "Open folder",
    "Διαγραφή…": "Delete…",
    "Επίλεξε πρώτα ένα κουτί από τη λίστα.": "Select a box from the list first.",
    "Δεν βρέθηκε ενεργή επιφάνεια.": "No active desktop found.",
    "Όνομα νέου κουτιού:": "New box name:",
    "Νέο όνομα για το κουτί:": "New name for the box:",
    "Εικονίδια Windows — ": "Windows icons — ",
    "κουτί": "box",
    "Εικονίδια επιφάνειας Windows που φαίνονται σε αυτό το κουτί:":
        "Windows desktop icons visible in this box:",
    "Κουτί: ": "Box: ",
    "Χρώμα": "Colour",
    "Επιλογή χρώματος…": "Choose colour…",
    "Μέγεθος εικονιδίων": "Icon size",
    "Απόσταση εικονιδίων": "Icon spacing",
    "Διαγραφή αυτού του κουτιού": "Delete this box",
    "Τέλος": "Done",
    "Αφαίρεση από αυτό το κουτί": "Remove from this box",
    "Ναυτικό": "Navy",
    "Φωτεινό": "Light",
    "Σκοτεινό": "Dark",
    "Θέμα:": "Theme:",
    "επόμενο": "next",
    " — Πληροφορίες": " — Info",
    "Κλείσιμο": "Close",
    "Αυτά δεν μπόρεσαν να προστεθούν:": "These could not be added:",
    "Η επιφάνεια δεν έχει εικονίδια αυτή τη στιγμή.": "The desktop has no icons right now.",
    "Αυτά παρέμειναν στη θέση τους:": "These were left in place:",
    "Οι ρυθμίσεις αποθηκεύτηκαν στο:": "Settings saved to:",
    "Οι ρυθμίσεις φορτώθηκαν. Όλα τα εικονίδια επανήλθαν στη θέση τους.":
        "Settings loaded. All icons were restored to their places.",
    "Γεια σου,": "Hello,",
    "Σου γράφω σχετικά με το Desktop Switch.": "I am writing about Desktop Switch.",
    "Μήνυμα: ": "Message: ",
    "Desktop Switch {version} — τι κάνει;": "Desktop Switch {version} — what it does",
    "Κάθε εικονική επιφάνεια των Windows γίνεται ξεχωριστός γραφικός χώρος, με δικά της εικονίδια — μία επιφάνεια για τη δουλειά, μία για τα προσωπικά.":
        "Each Windows virtual desktop becomes its own workspace with its own icons — one desktop for work, one for personal stuff.",
    "• Εικονίδια σε κάθε επιφάνεια: πρόσθετες συντομεύσεις ανά επιφάνεια, τα «Κοινόχρηστα» εικονίδια εμφανίζονται παντού.":
        "• Icons on every desktop: add shortcuts per desktop; the Shared icons show up everywhere.",
    "• Κουτιά στο desktop (σαν Fences): ομαδοποιείς εικονίδια σε κουτιά που μεγαλώνουν μόνα τους, με δικό σου χρώμα και μέγεθος — ένα κουτί ανά επιφάνεια.":
        "• Boxes on the desktop (like Fences): group icons into boxes that grow by themselves, with your own colour and size — one box per desktop.",
    "• Ταπετσαρία ανά επιφάνεια: κάθε επιφάνεια παίρνει τη δική της εικόνα.":
        "• Wallpaper per desktop: each desktop gets its own image.",
    "• Τίποτα δεν χάνεται: τα εικονίδια μετακινούνται σε φακέλους, δεν διαγράφονται ποτέ. Κλείσιμο, σφάλμα ή αλλαγή οθόνης — όλα γυρίζουν στη θέση τους, με αυτόματα αντίγραφα ασφαλείας των ρυθμίσεων.":
        "• Nothing is lost: icons are moved between folders, never deleted. Close, crash or monitor change — everything returns to its place, with automatic backups of the settings.",
    "Desktop Switch {version} — η επιφάνεια εργασίας σου, όπως θα έπρεπε να είναι!":
        "Desktop Switch {version} — your desktop, the way it should be!",
    "Τα Windows σου δίνουν πολλαπλές εικονικές επιφάνειες — αλλά η ίδια ακαταστασία εικονιδίων σε ακολουθεί παντού. Το Desktop Switch το αλλάζει αυτό: κάθε επιφάνεια γίνεται ο δικός σου χώρος, με τα δικά της εικονίδια, τα δικά της κουτιά και τη δική της ταπετσαρία.":
        "Windows gives you multiple virtual desktops — but the same mess of icons follows you everywhere. Desktop Switch changes that: each desktop becomes your own space, with its own icons, its own boxes and its own wallpaper.",
    "Γιατί να το δοκιμάσεις;": "Why try it?",
    "• Μία επιφάνεια για τη δουλειά, μία για τα προσωπικά, μία για τα παιχνίδια — κάθε μία με τα δικά της εικονίδια, και αλλάζεις χώρο με ένα Ctrl+Win+βέλος.":
        "• One desktop for work, one for personal stuff, one for games — each with its own icons, and you switch spaces with Ctrl+Win+arrow.",
    "• Κοινόχρηστα εικονίδια όπου τα χρειάζεσαι: ό,τι βάλεις στα «Κοινόχρηστα» εμφανίζεται σε όλες τις επιφάνειες.":
        "• Shared icons wherever you need them: whatever you put in Shared shows up on every desktop.",
    "• Κουτιά στυλ Fences πάνω στην επιφάνεια: ομαδοποιείς εικονίδια, μεγαλώνουν μόνα τους, με δικό σου χρώμα και μέγεθος — και κάθε επιφάνεια κρατά τα δικά της κουτιά.":
        "• Fences-style boxes on the desktop: group icons together, they grow by themselves, with your own colour and size — and each desktop keeps its own boxes.",
    "• Ταπετσαρία ανά επιφάνεια και ανά οθόνη: κάθε χώρος με τη δική του εικόνα, όπως ακριβώς τον φαντάζεσαι.":
        "• Wallpaper per desktop and per monitor: every space with its own image, exactly as you imagine it.",
    "• Ρίξε (drag) οτιδήποτε από τον Explorer πάνω στην επιφάνεια ή μέσα σε κουτί — το Desktop Switch το τοποθετεί μόνο του στη σωστή θέση.":
        "• Drag anything from Explorer onto the desktop or into a box — Desktop Switch puts it in the right place by itself.",
    "• Ασφάλεια πρώτα: τα εικονίδια δεν διαγράφονται ποτέ, ένα watchdog τα επαναφέρει όλα αν κλείσει η εφαρμογή απότομα, και οι ρυθμίσεις σου κρατούν αυτόματα αντίγραφα ασφαλείας.":
        "• Safety first: icons are never deleted, a watchdog restores them all if the app closes abruptly, and your settings keep automatic backups.",
    "Ελληνικά, από τον κατασκευαστή του — και η φόρμα επικοινωνίας είναι ακριβώς από κάτω, για απορίες και προτάσεις.":
        "In Greek, by its maker — and the contact form is right below, for questions and suggestions.",
    "Όλα τοπικά, χωρίς internet, χωρίς λογαριασμούς, χωρίς διαφημίσεις.":
        "All local, no internet, no accounts, no ads.",
    "Όλα τοπικά, χωρίς internet.": "Everything local, no internet.",
    " · Όλα τοπικά": " · All local",
    "Ερωτήσεις: {mail}": "Questions: {mail}",
    ("Το νέο εικονίδιο «{name}» βρίσκεται κάτω από ένα κουτί "
     "και δεν υπάρχει ελεύθερη θέση."):
        ("The new icon “{name}” is under a box and there is no free spot."),
    "Εργασία": "Work",
    "Προσωπικά": "Personal",
    "Gaming": "Gaming",
    "Έτοιμο ξεκίνημα σε 10 δευτερόλεπτα": "Ready to go in 10 seconds",
    ("Πάτα ένα κουμπί για να γεμίσει η αντίστοιχη επιφάνεια με έτοιμο σενάριο. "
     "Οι επιφάνειες που έχεις ήδη ρυθμίσει δεν αλλάζουν."):
        ("Press a button to fill that desktop with a ready-made scenario. "
         "Desktops you have already set up are left untouched."),
    "Δεν βρέθηκε άλλη επιφάνεια για αυτό το σενάριο.":
        "There is no other desktop for this scenario.",
    "Αυτή η επιφάνεια έχει ήδη ρυθμίσεις. Δεν άλλαξα τίποτα.":
        "This desktop already has settings. Nothing was changed.",
    "Δεν βρέθηκαν έτοιμα εικονίδια για αυτό το σενάριο. ":
        "No matching icons were found for this scenario. ",
    "Να δημιουργηθεί άδειο κουτί;": "Create an empty box anyway?",
    "Θα δημιουργηθεί ένα κουτί": "A box will be created",
    "με": "with",
    "εικονίδια στην επιφάνεια": "icons on desktop",
    "Δεν θα αλλάξουμε όσα έχεις ήδη φτιάξει. Συνέχεια;":
        "Everything you have already built stays as it is. Continue?",
    "Έγινε! ": "Done! ",
    "εικονίδια μπήκαν στο κουτί": "icons were added to the box",
    "Δεν μπόρεσαν να μπουν:": "Could not be added:",
}

_language = DEFAULT_LANGUAGE


def current_language():
    return _language


def set_language(language):
    global _language
    _language = language if language in LANGUAGES else DEFAULT_LANGUAGE
    return _language


def tr(text):
    """Translate a Greek source string; leave unknown text untouched."""
    if _language != "en" or not isinstance(text, str):
        return text
    return STRINGS.get(text, text)
