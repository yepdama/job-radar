import re
from typing import Tuple, List, Optional
from bs4 import BeautifulSoup
from models import JobListing

# Target tech cities and indicators for India
TARGET_LOCATIONS = [
    "india", "noida", "gurgaon", "gurugram", "delhi", "bangalore", "bengaluru",
    "hyderabad", "pune", "mumbai", "chennai"
]

# Core Java Backend & Distributed Systems Skills
CORE_BACKEND_SKILLS = [
    "java", "spring", "spring boot", "spring webflux", "webflux", "reactive",
    "r2dbc", "microservices", "microservice", "distributed systems", "distributed system",
    "kafka", "apache kafka", "redis", "dynamodb", "mysql", "aws", "sqs",
    "rest api", "restful", "caching", "concurrency", "multithreading",
    "high throughput", "event-driven", "jvm"
]

# High-signal bonus skills (Modern AI / Agentic & Python)
AI_PLATFORM_SKILLS = [
    "mcp", "model context protocol", "langgraph", "langchain", "tool calling",
    "fastapi", "django", "llm", "agentic", "vector", "rag"
]

EXCLUSION_KEYWORDS = [
    "manual test", "qa tester", "front-end developer", "frontend only",
    "flutter developer", "salesforce admin", "graphic designer", "ui/ux",
    "scrum master", "rtl design", "cadence", "asic", "fpga", "hspice",
    "analog mixed", "ios developer", "android developer", "intern", "internship",
    "director", "vice president", "vp", "manager", "staff", "principal"
]

RELEVANT_TEAMS = [
    "backend", "platform", "infrastructure", "distributed", "core services",
    "software engineering", "cloud", "data platform", "payments", "messaging",
    "foundation", "server"
]


# shortcut: assumes this much experience when config has no candidate.years_of_experience
DEFAULT_YEARS_EXPERIENCE = 3.0
POINTS_PER_MISSING_YEAR = 10.0

# "(3-5)", "(5-7) YOE", "(1 to 3)", "5+ years"; group 2 is the top of a range
TITLE_YEARS = re.compile(
    r"\b(\d{1,2})\s*(?:(?:-|–|to)\s*(\d{1,2})\s*\+?\s*(?:\)|years?|yrs?|yoe)|\+?\s*(?:years?|yrs?|yoe)\b)")
RANGE_END = r"\s*(?:\+|plus)?\s*(?:(?:-|–|to)\s*(\d{1,2})\s*\+?\s*)?"
JD_YEARS = [re.compile(p) for p in (
    # "5+ years of ... experience"
    r"\b(\d{1,2})(?:\.\d)?" + RANGE_END + r"(?:years?|yrs?)\b.{0,80}?\bexperience\b",
    # "Experience: 4-6 years"
    r"\bexperience\b[^\d]{0,30}?\b(\d{1,2})(?:\.\d)?" + RANGE_END + r"(?:years?|yrs?)\b",
)]
OPTIONAL_MARKERS = ("preferred", "nice to have", "a plus", "bonus")

ENTRY_TITLES = re.compile(
    r"\b(sde[ -]?(?:i|1)|(?:software (?:dev(?:elopment)? )?)?engineer[ -](?:i|1)|new grad|"
    r"(?:university )?graduate|fresher|trainee|apprentice)\b")
ENTRY_PENALTY = 20.0

# shortcut: fixed lists for a Java backend search; move to config.json if the target changes
OFF_TARGET_TITLES = re.compile(
    r"\b(sales|solutions? (?:architect|engineer)|consult(?:ing|ant)|support|security|detection|sre|"
    r"site reliability|machine learning|ml|kernel|linux|embedded|firmware|hardware|wlan|camera|"
    r"thermal|front[ -]?end)\b")
OWN_LANGUAGES = re.compile(r"\b(java|python)\b")
OTHER_LANGUAGES = r"c\+\+|c#|\.net|golang|ruby|rust|php|scala|typescript"
TITLE_OTHER_LANGUAGE = re.compile(
    rf"(?<![\w+#])({OTHER_LANGUAGES}|go(?![ -]to)|javascript|node(?:\.js)?|react|angular|"
    rf"kotlin|swift|ios|android)(?![\w+#])")
# "go", "swift" and the like are ordinary words in a description, so fewer names are searched there
TEXT_OTHER_LANGUAGE = re.compile(rf"(?<![\w+#])({OTHER_LANGUAGES})(?![\w+#])")
OTHER_LANGUAGE_PENALTY = 30.0


def extract_experience(title: str, description: str = "") -> Tuple[Optional[int], Optional[int]]:
    """(minimum, maximum) years a posting asks for. None where it does not say."""
    def years(match):
        low, high = match.group(1), match.group(2)
        return int(low), int(high) if high else None

    match = TITLE_YEARS.search(title.lower())
    if match:
        return years(match)
    # The first firm requirement is the headline one; later ones are usually extras
    for sentence in re.split(r"[;\n•]|\.(?!\d)", description.lower()):
        if any(marker in sentence for marker in OPTIONAL_MARKERS):
            continue
        for pattern in JD_YEARS:
            match = pattern.search(sentence)
            if match and int(match.group(1)) <= 20:
                return years(match)
    return None, None


def other_language(title: str, description: str) -> Optional[str]:
    """A language the role is built on instead of Java or Python, if any."""
    title, description = title.lower(), description.lower()
    if OWN_LANGUAGES.search(title):
        return None
    match = TITLE_OTHER_LANGUAGE.search(title)
    if not match and not OWN_LANGUAGES.search(description):
        match = TEXT_OTHER_LANGUAGE.search(description)
    return match.group(1) if match else None


def clean_html(raw_html: Optional[str]) -> str:
    if not raw_html:
        return ""
    # Keep block boundaries as line breaks so separate requirements stay separate
    raw_html = re.sub(r"(?i)<br\s*/?>|</(p|li|div|h[1-6]|ul|ol)>", "\n", raw_html)
    try:
        soup = BeautifulSoup(raw_html, "html.parser")
        return soup.get_text(separator=" ").strip()
    except Exception:
        return re.sub(r'<[^>]+>', ' ', raw_html).strip()


def is_target_location(location: str) -> bool:
    """Checks if location is India or an India-eligible remote position."""
    if not location:
        return True  # If unspecified, let through for JD inspection
    loc = location.lower()

    # Check for direct target city / country match
    if any(re.search(rf"\b{city}\b", loc) for city in TARGET_LOCATIONS):
        return True

    # Remote roles are accepted from any country
    if "remote" in loc or "virtual" in loc:
        return True

    return False


def filter_reason(title: str, location: str) -> Optional[str]:
    """Why a posting is ruled out on title or location alone, or None if it is not."""
    if not is_target_location(location):
        return f"Filtered: Non-target location ({location})"

    # Hard exclusion check (Hardware / QA / UI / Intern / Manager / Staff and above)
    # "Member of Technical Staff" is a mid-level title, not a Staff role
    checked_title = title.lower().replace("technical staff", "")
    for neg in EXCLUSION_KEYWORDS:
        if re.search(r'\b' + re.escape(neg) + r'\b', checked_title):
            return f"Filtered: Excluded role ({neg})"

    # Other kinds of role, unless the title itself says Java or backend
    if not re.search(r"\b(java|back[ -]?end)\b", checked_title):
        # Brackets often hold product names, such as "(Security Cloud)"
        other = OFF_TARGET_TITLES.search(re.sub(r"\([^)]*\)", "", checked_title))
        if other:
            return f"Filtered: Other role type ({other.group(1)})"
    return None


def score_job(job: JobListing, target_keywords: List[str] = None,
              candidate_years: Optional[float] = None) -> Tuple[float, List[str], str]:
    """
    Computes a tailored relevance score for backend and distributed systems roles:
    - Stack: Java / Spring Boot / Spring WebFlux / Kafka / Redis / AWS / Microservices
    - AI & Platform: LangGraph / MCP / FastAPI
    - Seniority: SDE-2 / Backend Engineer / Senior Backend, less any experience shortfall
    - Location: India tech hubs & India-eligible remote roles
    """
    reason = filter_reason(job.title, job.location or "")
    if reason:
        return 0.0, [], reason

    title_lower = job.title.lower()
    description = clean_html(job.full_description or job.description_snippet or "")
    clean_jd = " ".join(description.split())
    combined_text = f"{job.title} {job.team or ''} {clean_jd}".lower()

    matched_skills = []
    score = 0.0

    # 1. Base Score for passing filters
    score += 15.0

    # 2. Match Core Java & Distributed Systems Skills
    skills_pool = target_keywords or (CORE_BACKEND_SKILLS + AI_PLATFORM_SKILLS)
    for skill in skills_pool:
        pattern = r'\b' + re.escape(skill) + r'\b'
        if re.search(pattern, combined_text):
            matched_skills.append(skill)
            if skill in ["java", "spring", "spring boot", "spring webflux", "webflux", "kafka", "redis", "microservices", "distributed systems"]:
                score += 14.0
            elif skill in ["mcp", "langgraph", "fastapi", "aws", "dynamodb", "reactive", "r2dbc"]:
                score += 10.0
            else:
                score += 5.0

    # 3. Title & Seniority Relevance Bonus
    if re.search(r"\bjava\b", title_lower):
        score += 20.0
    if "backend" in title_lower or "back-end" in title_lower:
        score += 18.0
    if re.search(r"\b(sde[ -]?(ii|2)|software engineer (ii|2)|mts|member of technical staff)\b", title_lower):
        score += 20.0  # Perfect YoE sweet spot (3 years)
    elif any(k in title_lower for k in ["software engineer", "software development engineer", "sde", "engineer"]):
        score += 10.0
    if re.search(r"\b(senior|sr)\b", title_lower):
        score += 10.0

    # 4. Team Bonus
    team_text = f"{job.team or ''} {job.description_snippet or ''}".lower()
    for team in RELEVANT_TEAMS:
        if team in team_text or team in combined_text:
            score += 5.0
            break

    # Cap score at 100
    final_score = min(score, 100.0)

    warnings = []
    if candidate_years is None:
        candidate_years = DEFAULT_YEARS_EXPERIENCE

    # 5. Rank down roles built on another language
    language = other_language(job.title, description)
    if language:
        final_score -= OTHER_LANGUAGE_PENALTY
        warnings.append(f"Other language ({language})")

    # 6. Rank down roles asking for more, or less, experience than the candidate has
    low, high = extract_experience(job.title, description)
    if low is not None and low > candidate_years:
        final_score -= (low - candidate_years) * POINTS_PER_MISSING_YEAR
        warnings.append(f"Asks {low}+ yrs")
    elif high is not None and high < candidate_years:
        final_score -= (candidate_years - high) * POINTS_PER_MISSING_YEAR
        warnings.append(f"Asks {low}-{high} yrs")
    elif low is None and candidate_years >= 2 and ENTRY_TITLES.search(title_lower):
        final_score -= ENTRY_PENALTY
        warnings.append("Entry level")
    final_score = max(final_score, 0.0)

    # Format concise match summary
    skills_str = ", ".join(matched_skills[:4]) if matched_skills else "General Backend"
    team_str = job.team or "Platform"
    match_reason = f"Skills: [{skills_str}] | {team_str}"
    match_reason = " | ".join(warnings + [match_reason])

    return final_score, matched_skills, match_reason
