from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction

from forms_core.models import Form, Question

SLUG = "amfana-market-research"

TITLE = "Amfana – Market Research Survey"

DESCRIPTION = (
    "Connect. Match. Grow.\n\n"
    "We are researching how people in Malawi connect socially, find relationships, "
    "discover jobs and build professional networks. Your answers will help us decide "
    "whether a platform combining these services would be useful.\n\n"
    "Open to adults aged 18 and above. Taking part is voluntary and your answers are "
    "used for research only. It takes about 5 to 8 minutes."
)

T, P, C, K, D = "text", "paragraph", "choice", "checkbox", "dropdown"
ALL = "Select all that apply."

# (label, type, required, options, help text)
QUESTIONS = [
    # Respondent information
    ("What is your age group?", C, True,
     ["18–24", "25–34", "35–44", "45–54", "55 and above"], ""),
    ("What is your gender?", C, False,
     ["Male", "Female", "Prefer not to say", "Other"], "Optional."),
    ("Where do you currently live?", D, True,
     ["Blantyre", "Lilongwe", "Mzuzu", "Zomba", "Other urban area", "Rural area"], ""),
    ("What best describes your current occupation?", C, True,
     ["Student", "Employed (formal sector)", "Self-employed", "Business owner/entrepreneur",
      "Unemployed/job seeker", "Informal sector worker", "Other"], ""),

    # Current digital and social networking habits
    ("Which platforms do you currently use?", K, True,
     ["Facebook", "WhatsApp", "Instagram", "TikTok", "Snapchat", "LinkedIn", "Tinder",
      "Other dating applications", "Job websites", "Other"], ALL),
    ("How often do you use social networking platforms?", C, True,
     ["Several times a day", "Once a day", "A few times a week", "Occasionally", "Never"], ""),
    ("What do you primarily use these platforms for?", K, True,
     ["Communicating with friends and family", "Meeting new people",
      "Dating and romantic relationships", "Finding employment", "Professional networking",
      "Promoting my business", "Finding business opportunities", "Entertainment",
      "Learning and sharing knowledge"], ALL),
    ("What problems do you experience with existing social or networking platforms?", K, True,
     ["Fake profiles and scammers", "Difficulty finding genuine people",
      "Privacy and security concerns", "Too much irrelevant content",
      "Difficulty finding local opportunities", "Limited professional networking",
      "High data consumption", "No major problems", "Other (please specify)"], ALL),

    # Social connections and matchmaking
    ("Would you use a platform to meet new people in Malawi?", C, True,
     ["Definitely", "Probably", "Not sure", "Probably not", "Definitely not"], ""),
    ("What kind of connections would interest you?", K, True,
     ["Friendship", "Dating and romantic relationships", "Long-term relationships",
      "Professional connections", "Business partnerships",
      "Networking with people who share my interests"], ALL),
    ("What would make you trust someone you meet through an online platform?", K, True,
     ["Verified identity", "Verified phone number", "Profile photos",
      "Detailed profiles and interests", "Mutual connections",
      "Reporting and blocking features", "Strong privacy controls", "Other"], ALL),
    ("Would you be comfortable using a platform that includes both dating and professional "
     "networking, if the two experiences and profiles are kept separate?", C, True,
     ["Yes", "No", "Maybe"], ""),

    # Employment and professional opportunities
    ("Have you ever used an online platform to search for jobs, internships or attachments?", C, True,
     ["Yes, regularly", "Yes, occasionally", "No, but I would like to",
      "No, I am not interested"], ""),
    ("Where do you currently find employment opportunities?", K, True,
     ["Facebook groups/pages", "WhatsApp groups", "LinkedIn", "Job websites", "Newspapers",
      "Friends and personal connections", "Company websites", "Other"], ALL),
    ("Which professional services would be useful to you?", K, True,
     ["Job vacancies", "Internship and industrial attachment opportunities",
      "Scholarship and training opportunities", "CV and portfolio sharing",
      "Connecting with employers and recruiters", "Connecting with mentors",
      "Finding business partners", "Advertising my professional skills", "Other"], ALL),
    ("What is your biggest challenge when looking for employment or professional opportunities?",
     P, False, [], "Optional."),

    # Amfana concept evaluation
    ("How useful would such a platform be to you?", C, True,
     ["Extremely useful", "Very useful", "Moderately useful", "Slightly useful", "Not useful"],
     "Imagine one platform where you can make friends, find romantic relationships, chat and "
     "share content, discover jobs, internships and attachments, and connect with "
     "professionals and entrepreneurs."),
    ("Which of these services would you personally use most?", C, True,
     ["Social networking", "Dating and matchmaking", "Friendship", "Jobs and career opportunities",
      "Professional networking", "Business networking"], ""),
    ("Would you prefer these services in one application or separate applications?", C, True,
     ["One application with different sections", "Separate applications", "No preference"], ""),
    ("Which features would be most important to you?", K, True,
     ["Verified profiles", "Private messaging", "Voice notes", "Photo sharing",
      "Group conversations", "Location-based discovery", "Matching based on interests",
      "Job alerts", "CV and portfolio uploads", "Employer verification",
      "Business networking", "Low-data usage"], "Select up to five."),

    # Pricing and willingness to pay
    ("Would you pay for additional premium features on a platform like Amfana?", C, True,
     ["Yes", "No", "Maybe, depending on the features"], ""),
    ("Which pricing model would you prefer?", C, True,
     ["Completely free, supported by advertising",
      "Free basic membership with optional premium features",
      "Monthly subscription for all features", "Pay only for specific services",
      "No preference"], ""),
    ("If premium membership offered additional features, how much would you be willing "
     "to pay monthly?", C, True,
     ["Nothing – I prefer free services", "MWK 500–1,000", "MWK 1,001–2,500",
      "MWK 2,501–5,000", "MWK 5,001–10,000", "More than MWK 10,000"], ""),
    ("What would convince you to pay for premium membership?", K, True,
     ["Advanced matchmaking", "More daily likes or connections", "Seeing who liked my profile",
      "Increased profile visibility", "Verified profile badge", "Advanced job search",
      "Direct access to recruiters", "Professional networking tools",
      "Exclusive business opportunities", "None – I would not pay"], ALL),
    ("How would you prefer to pay?", C, False,
     ["Airtel Money", "TNM Mpamba", "Bank card", "Bank transfer", "Other"], ""),

    # Final feedback
    ("What is one thing you wish existing social networking, dating or job platforms did "
     "better in Malawi?", P, False, [], "Optional."),
    ("Would you be interested in testing Amfana when it launches?", C, True,
     ["Yes", "No", "Maybe"], ""),
    ("If you would like to take part in future testing, share your email address or phone number.",
     T, False, [], "Optional."),
]


class Command(BaseCommand):
    help = "Create the Amfana market research survey as a published form."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true",
                            help="Delete and rebuild the form's questions if it already exists.")
        parser.add_argument("--draft", action="store_true",
                            help="Create it unpublished instead of published.")

    @transaction.atomic
    def handle(self, *args, **opts):
        owner = get_user_model().objects.filter(is_superuser=True).order_by("id").first()
        form, created = Form.objects.get_or_create(
            slug=SLUG,
            defaults={"title": TITLE, "description": DESCRIPTION,
                      "is_published": not opts["draft"], "owner": owner},
        )
        if not created and form.questions.exists():
            if not opts["reset"]:
                self.stdout.write(self.style.WARNING(
                    f"'{SLUG}' already has questions. Use --reset to rebuild it "
                    "(this deletes its questions and their answers)."))
                return
            form.questions.all().delete()

        Question.objects.bulk_create(
            Question(form=form, order=(i + 1) * 10, label=label, type=qtype,
                     required=required, choices_text="\n".join(options), help_text=help_text)
            for i, (label, qtype, required, options, help_text) in enumerate(QUESTIONS)
        )
        self.stdout.write(self.style.SUCCESS(
            f"{'Created' if created else 'Rebuilt'} '{TITLE}' with {len(QUESTIONS)} questions. "
            f"Open it at /f/{SLUG}/"))