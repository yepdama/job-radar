from adapters.base import BaseJobAdapter
from adapters.amazon import AmazonAdapter
from adapters.qualcomm import QualcommAdapter
from adapters.phonepe import PhonePeAdapter
from adapters.oracle import OracleAdapter
from adapters.adobe import AdobeAdapter
from adapters.microsoft import MicrosoftAdapter
from adapters.greenhouse import GenericGreenhouseAdapter
from adapters.lever import GenericLeverAdapter
from adapters.ashby import GenericAshbyAdapter

__all__ = [
    "BaseJobAdapter",
    "AmazonAdapter",
    "QualcommAdapter",
    "PhonePeAdapter",
    "OracleAdapter",
    "AdobeAdapter",
    "MicrosoftAdapter",
    "GenericGreenhouseAdapter",
    "GenericLeverAdapter",
    "GenericAshbyAdapter"
]
