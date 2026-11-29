from adapters.eightfold import EightfoldAdapter


class MicrosoftAdapter(EightfoldAdapter):
    """Adapter for Microsoft Careers (powered by Eightfold AI)."""

    DOMAIN = "microsoft.com"
    HOST = "https://apply.careers.microsoft.com"
    JOB_HOST = "https://jobs.careers.microsoft.com"

    def __init__(self):
        super().__init__("Microsoft")
