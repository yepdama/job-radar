from adapters.eightfold import EightfoldAdapter


class QualcommAdapter(EightfoldAdapter):
    """Adapter for Qualcomm (hosted on Eightfold AI)."""

    DOMAIN = "qualcomm.com"
    HOST = JOB_HOST = "https://careers.qualcomm.com"

    def __init__(self):
        super().__init__("Qualcomm")
