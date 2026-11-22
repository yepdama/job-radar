import re
from typing import Tuple, List, Optional
from bs4 import BeautifulSoup
from models import JobListing

# Target tech cities and indicators for India
TARGET_LOCATIONS = [
    "india", "noida", "gurgaon", "gurugram", "delhi", "bangalore", "bengaluru",
    "hyderabad", "pune", "mumbai", "chennai"
]

# Explicit foreign locations to filter out even if "remote" is mentioned
FOREIGN_LOCATION_MARKERS = [
    "usa", "united states", "brazil", "canada", "mexico", "uk", "united kingdom",
    "london", "germany", "berlin", "france", "paris", "japan", "tokyo", "singapore",
    "australia", "sydney", "poland", "ireland", "dublin", "israel", "netherlands",
    "amsterdam", "austin", "chicago", "new york", "san francisco", "seattle",
    "california", "washington", "belgium", "croatia", "alabama", "berkeley"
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
    "director", "vice president", "vp"
]

RELEVANT_TEAMS = [
    "backend", "platform", "infrastructure", "distributed", "core services",
    "software engineering", "cloud", "data platform", "payments", "messaging",
    "foundation", "server"
]


def clean_html(raw_html: Optional[str]) -> str:
    if not raw_html:
        return ""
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
    if any(city in loc for city in TARGET_LOCATIONS):
        return True

    # Check if explicitly remote
    if "remote" in loc or "virtual" in loc:
        # If it says "remote - usa", "remote - brazil" etc., reject
        if any(marker in loc for marker in FOREIGN_LOCATION_MARKERS):
            return False
        return True

    # If it lists foreign locations without any India marker, reject
    if any(marker in loc for marker in FOREIGN_LOCATION_MARKERS):
        return False

    return False


def score_job(job: JobListing, target_keywords: List[str] = None) -> Tuple[float, List[str], str]:
    """
    Computes a tailored relevance score for backend and distributed systems roles:
    - Stack: Java / Spring Boot / Spring WebFlux / Kafka / Redis / AWS / Microservices
    - AI & Platform: LangGraph / MCP / FastAPI
    - Seniority: SDE-2 / Backend Engineer / Senior Backend
    - Location: India tech hubs & India-eligible remote roles
    """
    location = job.location or ""
    if not is_target_location(location):
        return 0.0, [], f"Filtered: Non-target location ({location})"

    title_lower = job.title.lower()

    # Hard exclusion check (Hardware / QA / UI / Intern / VP)
    for neg in EXCLUSION_KEYWORDS:
        if re.search(r'\b' + re.escape(neg) + r'\b', title_lower):
            return 0.0, [], f"Filtered: Excluded role ({neg})"

    clean_jd = clean_html(job.full_description or job.description_snippet or "")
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
    if "java" in title_lower:
        score += 20.0
    if "backend" in title_lower or "back-end" in title_lower:
        score += 18.0
    if any(k in title_lower for k in ["sde ii", "sde 2", "sde-2", "software engineer ii", "software engineer 2", "mts"]):
        score += 20.0  # Perfect YoE sweet spot (3 years)
    elif any(k in title_lower for k in ["software engineer", "software development engineer", "sde", "engineer"]):
        score += 10.0
    if "senior" in title_lower or "sr" in title_lower:
        score += 10.0

    # 4. Team Bonus
    team_text = f"{job.team or ''} {job.description_snippet or ''}".lower()
    for team in RELEVANT_TEAMS:
        if team in team_text or team in combined_text:
            score += 5.0
            break

    # Cap score at 100
    final_score = min(score, 100.0)

    # Format concise match summary
    skills_str = ", ".join(matched_skills[:4]) if matched_skills else "General Backend"
    team_str = job.team or "Platform"
    match_reason = f"Skills: [{skills_str}] | {team_str}"

    return final_score, matched_skills, match_reason
