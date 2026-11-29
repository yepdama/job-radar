import re
from typing import Tuple, List, Optional
from bs4 import BeautifulSoup
from models import JobListing

# Target tech cities and indicators for India
TARGET_LOCATIONS = [
    "india", "noida", "gurgaon", "gurugram", "delhi", "bangalore", "bengaluru",
    "hyderabad", "pune", "mumbai", "chennai"
]

# Words that do not tie a remote role to one region
OPEN_REMOTE_WORDS = re.compile(
    r"\b(remote|virtual|anywhere|global|worldwide|apac|asia|work from home|wfh|hybrid|fully)\b")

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

# "(3-5)", "(5-7) YOE", "(1 to 3)", "5+ years"
TITLE_YEARS = re.compile(
    r"\b(\d{1,2})\s*(?:(?:-|–|to)\s*\d{1,2}\s*\+?\s*(?:\)|years?|yrs?|yoe)|\+?\s*(?:years?|yrs?|yoe)\b)")
JD_YEARS = [re.compile(p) for p in (
    # "5+ years of ... experience"
    r"\b(\d{1,2})(?:\.\d)?\s*(?:\+|plus)?\s*(?:(?:-|–|to)\s*\d{1,2}\s*\+?\s*)?(?:years?|yrs?)\b.{0,80}?\bexperience\b",
    # "Experience: 4-6 years"
    r"\bexperience\b[^\d]{0,30}?\b(\d{1,2})(?:\.\d)?\s*(?:\+|plus)?\s*(?:(?:-|–|to)\s*\d{1,2}\s*\+?\s*)?(?:years?|yrs?)\b",
)]
OPTIONAL_MARKERS = ("preferred", "nice to have", "a plus", "bonus")

# shortcut: fixed list for a Java backend search; move to config.json if the target changes
OFF_TARGET_TITLES = re.compile(
    r"\b(sales|solutions? (?:architect|engineer)|consult(?:ing|ant)|support|security|detection|sre|"
    r"site reliability|machine learning|ml|kernel|linux|embedded|firmware|hardware|wlan|camera|"
    r"thermal|front[ -]?end)\b")
OFF_TARGET_PENALTY = 30.0
# Outside software titles, matching only these is usually a boilerplate language list
SOFTWARE_TITLES = re.compile(r"\b(software (?:dev(?:elopment)? )?(?:engineer|developer)|sde)\b")
LANGUAGE_SKILLS = {"java", "python"}
LANGUAGE_ONLY_PENALTY = 15.0


def extract_required_years(title: str, description: str = "") -> Optional[int]:
    """Minimum years of experience a posting asks for, or None if it does not say."""
    match = TITLE_YEARS.search(title.lower())
    if match:
        return int(match.group(1))
    # The first firm requirement is the headline one; later ones are usually extras
    for sentence in re.split(r"[;\n•]|\.(?!\d)", description.lower()):
        if any(marker in sentence for marker in OPTIONAL_MARKERS):
            continue
        for pattern in JD_YEARS:
            match = pattern.search(sentence)
            if match and int(match.group(1)) <= 20:
                return int(match.group(1))
    return None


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

    # Remote counts only when no other region is named: "Remote - US" is closed to India
    if "remote" in loc or "virtual" in loc:
        return not re.search(r"[a-z]", OPEN_REMOTE_WORDS.sub("", loc))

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

    # 5. Rank down other kinds of role, unless the title itself says Java or backend
    off_target = None
    if not re.search(r"\b(java|back[ -]?end)\b", title_lower):
        # Brackets often hold product names, such as "(Security Cloud)"
        off_target = OFF_TARGET_TITLES.search(re.sub(r"\([^)]*\)", "", title_lower))
        if off_target:
            final_score -= OFF_TARGET_PENALTY
        if (matched_skills and set(matched_skills) <= LANGUAGE_SKILLS
                and not SOFTWARE_TITLES.search(title_lower)):
            final_score -= LANGUAGE_ONLY_PENALTY

    # 6. Rank down roles asking for more experience than the candidate has
    required = extract_required_years(job.title, description)
    if candidate_years is None:
        candidate_years = DEFAULT_YEARS_EXPERIENCE
    shortfall = max(0.0, (required or 0) - candidate_years)
    final_score = max(final_score - shortfall * POINTS_PER_MISSING_YEAR, 0.0)

    # Format concise match summary
    skills_str = ", ".join(matched_skills[:4]) if matched_skills else "General Backend"
    team_str = job.team or "Platform"
    match_reason = f"Skills: [{skills_str}] | {team_str}"
    if off_target:
        match_reason = f"Other role type ({off_target.group(1)}) | {match_reason}"
    if shortfall:
        match_reason = f"Asks {required}+ yrs | {match_reason}"

    return final_score, matched_skills, match_reason
