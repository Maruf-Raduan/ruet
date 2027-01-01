"""Fixed texts for when the model can't write one, or wrote something we may not send."""

from app.explain.freeze_claims import FreezeState

CALLER = {
    "LOST": {
        "ENGLISH": "We are sorry. The money had already left before we could freeze it. Please "
        "make a police report (GD) and give your bank a copy.",
        "BANGLA": "আমরা দুঃখিত। ফ্রিজ করার আগেই টাকা চলে গেছে। থানায় জিডি করে একটি কপি ব্যাংকে দিন।",
        "BANGLISH": "Amra dukkhito. Freeze korar agei taka chole geche. Thanay GD kore ekta copy "
        "bank e din.",
    },
    "REJECTED": {
        "ENGLISH": "We checked your report against the bank records. They don't show a theft that "
        "we can act on, so nothing was frozen. If you have more information, please write again.",
        "BANGLA": "আপনার অভিযোগ আমরা ব্যাংকের রেকর্ডের সঙ্গে মিলিয়ে দেখেছি। রেকর্ডে এমন চুরির প্রমাণ নেই, তাই কিছু "
        "ফ্রিজ করা হয়নি। আরও তথ্য থাকলে আবার লিখুন।",
        "BANGLISH": "Apnar obhijog amra bank er record er sathe miliye dekhechi. Record e churir "
        "proman nei, tai kichu freeze kora hoyni. Aro tothyo thakle abar likhun.",
    },
    "DUPLICATE": {
        "ENGLISH": "This theft was already reported and is being handled. You don't need to do more.",
        "BANGLA": "এই চুরির অভিযোগ আগেই পাওয়া গেছে এবং তা নিয়ে কাজ হয়েছে। আপনাকে আর কিছু করতে হবে না।",
        "BANGLISH": "Ei churir obhijog agei pawa geche ebong kaj hoyeche. Apnake ar kichu korte "
        "hobe na.",
    },
    "RELEASED": {
        "ENGLISH": "We checked the payment, and the freeze on your account has been lifted. We are "
        "sorry for the trouble.",
        "BANGLA": "আমরা টাকাটি যাচাই করেছি এবং আপনার অ্যাকাউন্টের ফ্রিজ তুলে নেওয়া হয়েছে। অসুবিধার জন্য দুঃখিত।",
        "BANGLISH": "Amra taka ta jachai korechi ebong apnar account er freeze tule newa hoyeche. "
        "Osubidhar jonno dukkhito.",
    },
    "RELEASE_REFUSED": {
        "ENGLISH": "We can't lift this freeze now, because the bank records don't support it. "
        "Please visit your bank with your papers.",
        "BANGLA": "এখন এই ফ্রিজ তোলা যাচ্ছে না, কারণ ব্যাংকের রেকর্ড তা সমর্থন করে না। কাগজপত্র নিয়ে আপনার ব্যাংকে আসুন।",
        "BANGLISH": "Ekhon ei freeze tola jacche na, karon bank er record ta somorthon kore na. "
        "Kagojpotro niye apnar bank e asun.",
    },
    # For someone who reports a theft from an account they don't own
    "RECEIVED": {
        "ENGLISH": "Thank you, we received your report and are acting on it. The account owner "
        "should contact their bank and make a police report (GD).",
        "BANGLA": "ধন্যবাদ, আপনার অভিযোগ আমরা পেয়েছি এবং ব্যবস্থা নিচ্ছি। অ্যাকাউন্টের মালিক যেন নিজের ব্যাংকে যোগাযোগ "
        "করেন এবং থানায় জিডি করেন।",
        "BANGLISH": "Dhonnobad, apnar obhijog amra peyechi ebong babostha nicchi. Account er malik "
        "jeno nijer bank e jogajog koren ebong thanay GD koren.",
    },
    # For someone who asks about an account they don't own
    "NOT_YOUR_ACCOUNT": {
        "ENGLISH": "Thank you, we received your message. We can share details of an account only "
        "with its owner. Please ask the owner to contact their bank now if they see a payment "
        "they don't know, and to keep their PIN and codes secret.",
        "BANGLA": "ধন্যবাদ, আপনার বার্তা পেয়েছি। অ্যাকাউন্টের তথ্য শুধু তার মালিককে দেওয়া যায়। "
        "অচেনা লেনদেন দেখলে মালিক যেন এখনই নিজের ব্যাংকে যোগাযোগ করেন এবং পিন ও কোড গোপন রাখেন।",
        "BANGLISH": "Dhonnobad, apnar barta peyechi. Account er tothyo shudhu tar malik ke dewa "
        "jay. Ochena payment dekhle malik jeno ekhoni nijer bank e jogajog koren ebong PIN o "
        "code gopon rakhen.",
    },
    "NO_ANSWER": {
        "ENGLISH": "Sorry, we can't answer this right now. Please contact your branch.",
        "BANGLA": "দুঃখিত, এই মুহূর্তে উত্তর দিতে পারছি না। অনুগ্রহ করে আপনার শাখায় যোগাযোগ করুন।",
        "BANGLISH": "Dukkhito, ei muhurte uttor dite parchi na. Doya kore apnar branch e jogajog "
        "korun.",
    },
}

# Sentences about a theft in which money was held or came back. `closing_text` picks them.
THEFT = {
    "PERMANENT": {
        "ENGLISH": "{amount:,} Tk is frozen permanently, so nobody can take it out.",
        "BANGLA": "{amount:,} টাকা স্থায়ীভাবে ফ্রিজ করা আছে, তাই কেউ তুলতে পারবে না।",
        "BANGLISH": "{amount:,} taka sthayibhabe freeze kora ache, tai keu tulte parbe na.",
    },
    "TEMPORARY": {
        "ENGLISH": "{amount:,} Tk is frozen for a short time only, so it can still be lost.",
        "BANGLA": "{amount:,} টাকা শুধু অল্প সময়ের জন্য ফ্রিজ করা আছে, তাই টাকাটি এখনো পুরোপুরি নিরাপদ নয়।",
        "BANGLISH": "{amount:,} taka shudhu olpo somoyer jonno freeze kora ache, tai taka ta "
        "ekhono puropuri nirapod noy.",
    },
    "REST": {
        "ENGLISH": "We could not freeze the rest.",
        "BANGLA": "বাকি টাকা আমরা ফ্রিজ করতে পারিনি।",
        "BANGLISH": "Baki taka amra freeze korte parini.",
    },
    "CAME_BACK": {
        "ENGLISH": "Money from this payment came back to your account. Please check your balance.",
        "BANGLA": "এই লেনদেনের টাকা আপনার অ্যাকাউন্টে ফেরত এসেছে। অনুগ্রহ করে ব্যালেন্স দেখে নিন।",
        "BANGLISH": "Ei payment er taka apnar account e ferot esheche. Doya kore balance dekhe nin.",
    },
    "NEXT": {
        "ENGLISH": "Please make a police report (GD) and ask your branch what you can do next.",
        "BANGLA": "থানায় জিডি করুন এবং এরপর কী করতে পারেন তা আপনার শাখায় গিয়ে জেনে নিন।",
        "BANGLISH": "Thanay GD korun ebong erpor ki korte paren ta apnar branch e giye jene nin.",
    },
    "NEXT_WITH_REPORT": {
        "ENGLISH": "We have your police report. Please ask your branch what you can do next.",
        "BANGLA": "আপনার জিডির কপি আমরা পেয়েছি। এরপর কী করতে পারেন তা আপনার শাখায় গিয়ে জেনে নিন।",
        "BANGLISH": "Apnar GD copy amra peyechi. Erpor ki korte paren ta apnar branch e giye "
        "jene nin.",
    },
}


def caller_text(key: str, language: str) -> str:
    texts = CALLER[key]
    return texts.get(language, texts["ENGLISH"])


def closing_text(outcome: str, language: str, state: FreezeState, has_report: bool = False) -> str:
    """The fixed text for the owner, with the freezes as they are stored."""
    next_step = "NEXT_WITH_REPORT" if has_report else "NEXT"
    if state.stolen and state.total:
        parts = [
            ("PERMANENT", state.permanent),
            ("TEMPORARY", state.temporary),
            ("REST", max(0, state.stolen - state.total)),
            (next_step, 1),
        ]
    elif outcome in ("RECOVERED", "PARTIAL"):  # Nothing is frozen, so money came back
        parts = [("CAME_BACK", 1), (next_step, 1)]
    else:
        return caller_text(outcome, language)
    texts = [THEFT[key].get(language, THEFT[key]["ENGLISH"]).format(amount=amount)
             for key, amount in parts if amount]  # fmt: skip
    return " ".join(texts)
