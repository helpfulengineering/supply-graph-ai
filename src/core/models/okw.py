import hashlib
import json
import math
from collections import Counter
from dataclasses import dataclass, field, fields
from datetime import date, datetime
from enum import Enum
from typing import Any, Dict, List, Optional
from uuid import UUID, uuid4, uuid5


class FacilityStatus(Enum):
    """Status of manufacturing facility"""

    ACTIVE = "Active"
    PLANNED = "Planned"
    TEMPORARY_CLOSURE = "Temporary Closure"
    CLOSED = "Closed"


# OKW's four-state facility lifecycle onto the three Maps of Making publishes.
# `Planned` has no MoM equivalent: it is not yet a place you can visit, and
# `dormant` is the only value that says so without claiming it has closed.
_MOM_OPERATIONAL_STATE = {
    FacilityStatus.ACTIVE: "active",
    FacilityStatus.PLANNED: "dormant",
    FacilityStatus.TEMPORARY_CLOSURE: "dormant",
    FacilityStatus.CLOSED: "closed",
}


class AccessType(Enum):
    """How manufacturing equipment is accessed"""

    RESTRICTED = "Restricted"
    RESTRICTED_PUBLIC = "Restricted with public hours"
    SHARED = "Shared space"
    PUBLIC = "Public"
    MEMBERSHIP = "Membership"


class BatchSize(Enum):
    """Typical batch size ranges"""

    SMALL = "0 -- 50 units"
    MEDIUM = "50 -- 500 units"
    LARGE = "500 -- 5000 units"
    XLARGE = "5000 + units"


class MachineStatus(Enum):
    """Whether a machine can be used. A machine without one is operational."""

    OPERATIONAL = "operational"
    DOWN = "down"
    BROKEN = "broken"
    RETIRED = "retired"


class RetiredReason(Enum):
    REPLACED = "replaced"
    SOLD = "sold"
    SCRAPPED = "scrapped"
    OTHER = "other"


class MachineSourceKind(Enum):
    MANUAL = "manual"
    API = "api"
    IMPORT = "import"


def _revision(record: Any) -> str:
    """Changes whenever the stored record does.

    Only for the record's creator: it covers fields nobody else sees, and a hash
    can be tested against guesses.
    """
    stored = json.dumps(record.to_dict(), sort_keys=True, default=str)
    return hashlib.sha256(stored.encode()).hexdigest()[:16]


def _known(cls: type, data: Any) -> Dict[str, Any]:
    """The entries of ``data`` that name a field of ``cls`` and hold a value."""
    if not isinstance(data, dict):
        return {}
    return {f.name: data[f.name] for f in fields(cls) if data.get(f.name) is not None}


def _parse(cls: type, data: Any) -> Any:
    """``cls.from_dict(data)``, or None when there is no object to parse."""
    return cls.from_dict(data) if data and isinstance(data, dict) else None


def _parse_list(cls: type, items: Any) -> List[Any]:
    return [cls.from_dict(item) for item in items or [] if isinstance(item, dict)]


@dataclass
class Address:
    """Location address information"""

    number: Optional[str] = None
    street: Optional[str] = None
    district: Optional[str] = None
    city: Optional[str] = None
    region: Optional[str] = None
    country: Optional[str] = None
    postcode: Optional[str] = None

    def to_dict(self) -> Dict:
        """Convert to dictionary, omitting None values"""
        return {k: v for k, v in self.__dict__.items() if v is not None}


@dataclass
class What3Words:
    """What3Words geolocation reference"""

    words: str
    language: str  # ISO 639-2 or ISO 639-3 language code


@dataclass
class Coordinates:
    """Geographic coordinates parsed from the OKW decimal-degrees string."""

    latitude: float
    longitude: float

    def to_dict(self) -> Dict:
        """Serialize as {lat, lon} (matches the SpaceAPI/MoM convention)."""
        return {"lat": self.latitude, "lon": self.longitude}


def parse_decimal_degrees(value: Optional[str]) -> Optional["Coordinates"]:
    """Parse an OKW ``gps_coordinates`` string into typed ``Coordinates``.

    The OKW standard stores GPS coordinates as a single decimal-degrees string
    (e.g. ``"42.3588, -71.0578"``). This is the one place that parsing lives, so
    the map serialization and the MoM/SpaceAPI bridge don't each reinvent it.

    Returns ``None`` when the value is absent, not a ``"lat, lon"`` pair, or out
    of the valid latitude/longitude range.
    """
    if not value or not isinstance(value, str):
        return None
    parts = value.split(",")
    if len(parts) != 2:
        return None
    try:
        lat = float(parts[0].strip())
        lon = float(parts[1].strip())
    except (ValueError, TypeError):
        return None
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        return None
    return Coordinates(latitude=lat, longitude=lon)


@dataclass
class Location:
    """Location information with multiple addressing options"""

    address: Optional[Address] = None
    gps_coordinates: Optional[str] = None  # Decimal degrees
    directions: Optional[str] = None
    what3words: Optional[What3Words] = None
    city: Optional[str] = None
    region: Optional[str] = None
    country: Optional[str] = None

    def coordinates(self) -> Optional["Coordinates"]:
        """Typed view of ``gps_coordinates``; ``None`` if absent or unparseable."""
        return parse_decimal_degrees(self.gps_coordinates)

    def to_dict(self) -> Dict:
        """Convert to dictionary"""
        result = {}
        if self.address:
            addr_dict = self.address.to_dict()
            if addr_dict:
                result["address"] = addr_dict
        if self.gps_coordinates:
            result["gps_coordinates"] = self.gps_coordinates
            # Structured coordinates alongside the raw spec string, so consumers
            # (e.g. the web map) get numeric lat/lon without re-parsing.
            coords = self.coordinates()
            if coords:
                result["coordinates"] = coords.to_dict()
        if self.directions:
            result["directions"] = self.directions
        if self.what3words:
            result["what3words"] = {
                "words": self.what3words.words,
                "language": self.what3words.language,
            }
        if self.city:
            result["city"] = self.city
        if self.region:
            result["region"] = self.region
        if self.country:
            result["country"] = self.country
        return result

    @classmethod
    def from_dict(cls, data: Dict) -> "Location":
        values = _known(cls, data)
        values["address"] = Address(**_known(Address, data.get("address")))
        words = values.pop("what3words", None)
        if isinstance(words, dict) and "words" in words:
            values["what3words"] = What3Words(
                words=words["words"], language=words.get("language", "")
            )
        return cls(**values)


@dataclass
class Contact:
    """Contact information"""

    landline: Optional[str] = None
    mobile: Optional[str] = None
    fax: Optional[str] = None
    email: Optional[str] = None
    whatsapp: Optional[str] = None

    def to_dict(self) -> Dict:
        """Convert to dictionary, omitting None values"""
        return {k: v for k, v in self.__dict__.items() if v is not None}


@dataclass
class SocialMedia:
    """Social media information"""

    facebook: Optional[str] = None
    twitter: Optional[str] = None
    instagram: Optional[str] = None
    other_urls: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict:
        """Convert to dictionary, omitting None scalar values and empty lists"""
        result = {}
        for key in ("facebook", "twitter", "instagram"):
            val = getattr(self, key)
            if val is not None:
                result[key] = val
        if self.other_urls:
            result["other_urls"] = self.other_urls
        return result


@dataclass
class Agent:
    """Person or organization associated with a facility"""

    name: str
    location: Optional[Location] = None
    contact_person: Optional[str] = None
    bio: Optional[str] = None
    website: Optional[str] = None
    languages: List[str] = field(default_factory=list)  # ISO 639 codes
    mailing_list: Optional[str] = None
    images: List[str] = field(default_factory=list)
    contact: Optional[Contact] = field(default_factory=Contact)
    social_media: Optional[SocialMedia] = field(default_factory=SocialMedia)

    def to_dict(self) -> Dict:
        """Convert to dictionary"""
        result = {"name": self.name}

        # Add optional fields that are not None
        if self.location:
            result["location"] = self.location.to_dict()
        if self.contact_person:
            result["contact_person"] = self.contact_person
        if self.bio:
            result["bio"] = self.bio
        if self.website:
            result["website"] = self.website
        if self.languages:
            result["languages"] = self.languages
        if self.mailing_list:
            result["mailing_list"] = self.mailing_list
        if self.images:
            result["images"] = self.images

        # Add contact info if any field is set
        if self.contact:
            contact_dict = self.contact.to_dict()
            if contact_dict:
                result["contact"] = contact_dict

        # Add social media if any field is set
        if self.social_media:
            social_dict = self.social_media.to_dict()
            if social_dict:
                result["social_media"] = social_dict

        return result

    @classmethod
    def from_dict(cls, data: Dict) -> "Agent":
        """Parse an agent, whose contact channels OKW nests under ``contact``.

        Channels written flat (``email``, ``phone``, ``url``) are read too: the
        web form sent that shape, and so may other clients.
        """
        nested = data.get("contact")
        channels = {
            "landline": data.get("phone"),
            **data,
            **(nested if isinstance(nested, dict) else {}),
        }
        values = _known(cls, {"website": data.get("url"), "name": "", **data})
        values["location"] = _parse(Location, data.get("location"))
        values["contact"] = Contact(**_known(Contact, channels))
        values["social_media"] = SocialMedia(
            **_known(SocialMedia, data.get("social_media"))
        )
        return cls(**values)


@dataclass
class CircularEconomy:
    """Circular economy related information"""

    applies_principles: bool = False
    description: Optional[str] = None
    by_products: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict:
        """Convert to dictionary. Returns empty dict when applies_principles is False."""
        if not self.applies_principles:
            return {}
        result: Dict = {"applies_principles": True}
        if self.description:
            result["description"] = self.description
        if self.by_products:
            result["by_products"] = self.by_products
        return result


@dataclass
class HumanCapacity:
    """Human capacity information"""

    headcount: Optional[int] = None
    # Maker fields to be added in future version

    def to_dict(self) -> Dict:
        """Convert to dictionary. Returns empty dict when no capacity data is set."""
        if self.headcount is None:
            return {}
        return {"headcount": self.headcount}


@dataclass
class InnovationSpace:
    """Innovation space information"""

    staff: Optional[int] = None
    learning_resources: List[str] = field(default_factory=list)
    services: List[str] = field(default_factory=list)
    footfall: Optional[int] = None
    residencies: bool = False

    def to_dict(self) -> Dict:
        """Convert to dictionary, omitting unset/empty fields"""
        result = {}
        if self.staff is not None:
            result["staff"] = self.staff
        if self.learning_resources:
            result["learning_resources"] = self.learning_resources
        if self.services:
            result["services"] = self.services
        if self.footfall is not None:
            result["footfall"] = self.footfall
        if self.residencies:
            result["residencies"] = True
        return result


@dataclass
class Material:
    """Material information"""

    material_type: str  # Wikipedia URL
    manufacturer: Optional[str] = None
    brand: Optional[str] = None
    supplier_location: Optional[Location] = None

    def to_dict(self) -> Dict:
        """Convert to dictionary"""
        result = {"material_type": self.material_type}

        if self.manufacturer:
            result["manufacturer"] = self.manufacturer
        if self.brand:
            result["brand"] = self.brand
        if self.supplier_location:
            result["supplier_location"] = self.supplier_location.to_dict()

        return result

    @classmethod
    def from_dict(cls, data: Dict) -> "Material":
        values = _known(cls, {"material_type": "", **data})
        values["supplier_location"] = _parse(Location, data.get("supplier_location"))
        return cls(**values)


@dataclass
class MachineSource:
    """How a machine was entered. The URL is shown, never fetched."""

    kind: MachineSourceKind
    url: Optional[str] = None

    def to_dict(self) -> Dict:
        return {"kind": self.kind.value, **({"url": self.url} if self.url else {})}

    @classmethod
    def from_dict(cls, data: Dict) -> "MachineSource":
        return cls(kind=MachineSourceKind(data["kind"]), url=data.get("url"))


def _finite(value: Any) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"not a finite number: {value}")
    return number


_SIZE_FIELDS = (
    "bed_size",
    "build_volume",
    "laser_power",
    "nozzle_size",
    "working_surface",
    "x_travel",
    "y_travel",
    "z_travel",
    "turning_capacity",
    "distance_between_centres",
)

# Fields whose stored form differs from the value held here.
_EQUIPMENT_PARSERS = {
    "id": str,
    "status": MachineStatus,
    "status_changed_at": lambda v: datetime.fromisoformat(str(v)),
    "expected_return": lambda v: date.fromisoformat(str(v)),
    "retired_reason": RetiredReason,
    "source": MachineSource.from_dict,
    **{name: _finite for name in _SIZE_FIELDS},
}


@dataclass
class Equipment:
    """Manufacturing equipment specification"""

    equipment_type: str  # Wikipedia URL reference
    manufacturing_process: str  # Wikipedia URL reference
    make: Optional[str] = None
    model: Optional[str] = None
    serial_number: Optional[str] = None
    location: Optional[Location] = None
    condition: Optional[str] = None
    notes: Optional[str] = None
    owner: Optional[Agent] = None
    quantity: Optional[int] = None
    throughput: Optional[str] = None
    power_rating: Optional[int] = None  # Watts
    materials_worked: List[Material] = field(default_factory=list)
    maintenance_schedule: Optional[str] = None
    usage_levels: Optional[str] = None
    tolerance_class: Optional[str] = None  # ISO 2768
    current_firmware: Optional[str] = None
    uninterrupted_power_supply: bool = False

    # Machine registry (OHM additions to OKW)
    id: Optional[str] = None
    name: Optional[str] = None
    status: Optional[MachineStatus] = None
    status_changed_at: Optional[datetime] = None
    expected_return: Optional[date] = None  # informational, only with DOWN
    retired_reason: Optional[RetiredReason] = None
    replaced_by: Optional[str] = None  # id of a machine in the same facility
    source: Optional[MachineSource] = None

    # Common specific properties
    axes: Optional[int] = None
    bed_size: Optional[float] = None  # mm
    build_volume: Optional[float] = None  # mm^3
    computer_controlled: bool = False
    extraction_system: bool = False
    laser_power: Optional[float] = None  # Watts
    nozzle_size: Optional[float] = None  # mm
    working_surface: Optional[float] = None  # mm
    x_travel: Optional[float] = None  # mm
    y_travel: Optional[float] = None  # mm
    z_travel: Optional[float] = None  # mm
    turning_capacity: Optional[float] = None  # mm, swing
    distance_between_centres: Optional[float] = None  # mm

    # Additional properties can be stored in this dict
    additional_properties: Dict[str, any] = field(default_factory=dict)

    def to_dict(self) -> Dict:
        """Convert to dictionary"""
        # Start with basic properties
        result = {
            "equipment_type": self.equipment_type,
            "manufacturing_process": self.manufacturing_process,
        }

        # Add optional basic fields
        for field in [
            "make",
            "model",
            "serial_number",
            "condition",
            "notes",
            "quantity",
            "throughput",
            "power_rating",
            "maintenance_schedule",
            "usage_levels",
            "tolerance_class",
            "current_firmware",
            "id",
            "name",
            "replaced_by",
            "axes",
        ]:
            value = getattr(self, field)
            if value is not None:
                result[field] = value

        # Add boolean fields
        for field in [
            "uninterrupted_power_supply",
            "computer_controlled",
            "extraction_system",
        ]:
            value = getattr(self, field)
            if value:
                result[field] = value

        # Add complex fields
        if self.location:
            result["location"] = self.location.to_dict()
        if self.owner:
            result["owner"] = self.owner.to_dict()
        if self.materials_worked:
            result["materials_worked"] = [m.to_dict() for m in self.materials_worked]

        if self.source:
            result["source"] = self.source.to_dict()

        for field in ["status", "retired_reason"]:
            value = getattr(self, field)
            if value is not None:
                result[field] = value.value
        for field in ["status_changed_at", "expected_return"]:
            value = getattr(self, field)
            if value is not None:
                result[field] = value.isoformat()
        for field in _SIZE_FIELDS:
            value = getattr(self, field)
            if value is not None:
                # 305.0 as 305, so it reads and hashes the same either way.
                result[field] = int(value) if value == int(value) else value

        # A field set here wins over an unreadable value kept from loading.
        return {**self.additional_properties, **result}

    revision = _revision

    @classmethod
    def from_dict(cls, data: Dict) -> "Equipment":
        """Parse a machine, keeping what we do not know or cannot read.

        Both go into ``additional_properties``: older records may use a name
        that is now a field for something else.
        """
        values = _known(
            cls, {"equipment_type": "", "manufacturing_process": "", **data}
        )
        values["location"] = _parse(Location, data.get("location"))
        values["owner"] = _parse(Agent, data.get("owner"))
        values["materials_worked"] = _parse_list(Material, data.get("materials_worked"))
        names = {f.name for f in fields(cls)}
        extra = {
            **values.get("additional_properties", {}),
            **{k: v for k, v in data.items() if k not in names},
        }
        for key, parse in _EQUIPMENT_PARSERS.items():
            if key in values:
                try:
                    values[key] = parse(values[key])
                except (KeyError, TypeError, ValueError):
                    extra[key] = values.pop(key)
        values["additional_properties"] = extra
        return cls(**values)


@dataclass
class RecordData:
    """Information about the data record itself"""

    date_created: datetime
    created_by: Agent
    last_updated: Optional[datetime] = None
    updated_by: Optional[Agent] = None
    date_verified: Optional[datetime] = None
    verified_by: Optional[Agent] = None
    data_collection_method: Optional[str] = None

    def to_dict(self) -> Dict:
        """Convert to dictionary with ISO-formatted datetime fields"""
        result: Dict = {
            "date_created": self.date_created.isoformat(),
            "created_by": self.created_by.to_dict(),
        }
        if self.last_updated:
            result["last_updated"] = self.last_updated.isoformat()
        if self.updated_by:
            result["updated_by"] = self.updated_by.to_dict()
        if self.date_verified:
            result["date_verified"] = self.date_verified.isoformat()
        if self.verified_by:
            result["verified_by"] = self.verified_by.to_dict()
        if self.data_collection_method:
            result["data_collection_method"] = self.data_collection_method
        return result

    @classmethod
    def from_dict(cls, data: Dict) -> Optional["RecordData"]:
        """Parse record metadata, or None when it is not readable.

        It was ignored on load for a long time, so stored records may hold
        anything here. That must not make the facility itself unloadable.
        """
        values = _known(cls, data)
        try:
            for key in ("date_created", "last_updated", "date_verified"):
                if key in values:
                    values[key] = datetime.fromisoformat(values[key])
            for key in ("created_by", "updated_by", "verified_by"):
                if key in values:
                    values[key] = Agent.from_dict(values[key])
            return cls(**values)
        except (AttributeError, TypeError, ValueError):
            return None


def _with_ids(facility_id: UUID, machines: Any) -> List[Dict]:
    """Give each machine that has no id a predictable one.

    Derived from the facility and the entry, so every load agrees on it until a
    save writes it down. Identical entries differ by their position.
    """
    seen: Counter = Counter()
    result = []
    for machine in machines or []:
        if not isinstance(machine, dict):
            continue
        if not machine.get("id"):
            machine = {k: v for k, v in machine.items() if k != "id"}
            entry = json.dumps(machine, sort_keys=True, default=str)
            machine["id"] = str(uuid5(facility_id, f"{entry}#{seen[entry]}"))
            seen[entry] += 1
        result.append(machine)
    return result


@dataclass
class ManufacturingFacility:
    """Primary OKW Manufacturing Facility class"""

    name: str
    location: Location
    facility_status: FacilityStatus
    id: UUID = field(default_factory=uuid4)
    owner: Optional[Agent] = None
    contact: Optional[Agent] = None
    affiliations: List[Agent] = field(default_factory=list)
    opening_hours: Optional[str] = None
    description: Optional[str] = None
    date_founded: Optional[date] = None
    access_type: AccessType = AccessType.RESTRICTED
    wheelchair_accessibility: Optional[str] = None
    equipment: List[Equipment] = field(default_factory=list)
    manufacturing_processes: List[str] = field(default_factory=list)  # Wikipedia URLs
    typical_batch_size: Optional[BatchSize] = None
    floor_size: Optional[int] = None  # square meters
    storage_capacity: Optional[str] = None
    typical_materials: List[Material] = field(default_factory=list)
    certifications: List[str] = field(default_factory=list)
    backup_generator: Optional[bool] = False
    uninterrupted_power_supply: Optional[bool] = False
    road_access: Optional[bool] = False
    loading_dock: Optional[bool] = False
    maintenance_schedule: Optional[str] = None
    typical_products: List[str] = field(default_factory=list)
    partners_funders: List[Agent] = field(default_factory=list)
    customer_reviews: List[str] = field(default_factory=list)

    # Sub-property collections
    circular_economy: CircularEconomy = field(default_factory=CircularEconomy)
    human_capacity: HumanCapacity = field(default_factory=HumanCapacity)
    innovation_space: InnovationSpace = field(default_factory=InnovationSpace)

    # Record metadata
    record_data: Optional[RecordData] = None

    # Domain metadata
    domain: Optional[str] = None  # "manufacturing" or "cooking"

    def to_dict(self) -> Dict:
        """Convert to dictionary representation"""
        result = {
            "id": str(self.id),
            "name": self.name,
            "location": self.location.to_dict(),
            "facility_status": self.facility_status.value,
        }

        # Add optional fields
        if self.owner:
            result["owner"] = self.owner.to_dict()
        if self.contact:
            result["contact"] = self.contact.to_dict()
        if self.affiliations:
            result["affiliations"] = [a.to_dict() for a in self.affiliations]
        if self.opening_hours:
            result["opening_hours"] = self.opening_hours
        if self.description:
            result["description"] = self.description
        if self.date_founded:
            result["date_founded"] = self.date_founded.isoformat()

        result["access_type"] = self.access_type.value

        if self.wheelchair_accessibility:
            result["wheelchair_accessibility"] = self.wheelchair_accessibility
        # Always include equipment if it exists (even if empty list)
        if self.equipment is not None:
            result["equipment"] = [e.to_dict() for e in self.equipment]
        # Always include manufacturing_processes if it exists (even if empty list)
        if self.manufacturing_processes is not None:
            result["manufacturing_processes"] = self.manufacturing_processes
        if self.typical_batch_size:
            result["typical_batch_size"] = self.typical_batch_size.value
        if self.floor_size:
            result["floor_size"] = self.floor_size
        if self.storage_capacity:
            result["storage_capacity"] = self.storage_capacity
        # Always include typical_materials if it exists (even if empty list)
        if self.typical_materials is not None:
            result["typical_materials"] = [m.to_dict() for m in self.typical_materials]
        # Always include certifications if it exists (even if empty list)
        if self.certifications is not None:
            result["certifications"] = self.certifications

        # Boolean properties
        for field in [
            "backup_generator",
            "uninterrupted_power_supply",
            "road_access",
            "loading_dock",
        ]:
            if getattr(self, field):
                result[field] = True

        if self.maintenance_schedule:
            result["maintenance_schedule"] = self.maintenance_schedule
        if self.typical_products:
            result["typical_products"] = self.typical_products
        if self.partners_funders:
            result["partners_funders"] = [p.to_dict() for p in self.partners_funders]
        if self.customer_reviews:
            result["customer_reviews"] = self.customer_reviews

        # Sub-property collections
        ce_dict = self.circular_economy.to_dict()
        if ce_dict:
            result["circular_economy"] = ce_dict

        hc_dict = self.human_capacity.to_dict()
        if hc_dict:
            result["human_capacity"] = hc_dict

        is_dict = self.innovation_space.to_dict()
        if is_dict:
            result["innovation_space"] = is_dict

        if self.record_data:
            result["record_data"] = self.record_data.to_dict()

        # Domain field
        if self.domain:
            result["domain"] = self.domain

        return result

    revision = _revision

    @classmethod
    def from_dict(cls, data: Dict) -> "ManufacturingFacility":
        """Create a ManufacturingFacility instance from a dictionary"""
        values = _known(cls, data)
        facility_id = UUID(str(data["id"])) if data.get("id") else uuid4()
        values.update(
            id=facility_id,
            name=data.get("name", ""),
            location=Location.from_dict(data.get("location") or {}),
            facility_status=FacilityStatus(data.get("facility_status", "Active")),
            owner=_parse(Agent, data.get("owner")),
            contact=_parse(Agent, data.get("contact")),
            affiliations=_parse_list(Agent, data.get("affiliations")),
            partners_funders=_parse_list(Agent, data.get("partners_funders")),
            equipment=_parse_list(
                Equipment, _with_ids(facility_id, data.get("equipment"))
            ),
            typical_materials=_parse_list(Material, data.get("typical_materials")),
            circular_economy=CircularEconomy(
                **_known(CircularEconomy, data.get("circular_economy"))
            ),
            human_capacity=HumanCapacity(
                **_known(HumanCapacity, data.get("human_capacity"))
            ),
            innovation_space=InnovationSpace(
                **_known(InnovationSpace, data.get("innovation_space"))
            ),
            record_data=_parse(RecordData, data.get("record_data")),
        )
        for key, parse in (
            ("date_founded", date.fromisoformat),
            ("access_type", AccessType),
            ("typical_batch_size", BatchSize),
        ):
            raw = values.pop(key, None)
            if raw:
                values[key] = parse(raw)
        return cls(**values)

    def validate(self) -> bool:
        """
        Validate that all required fields are present and properly formatted.
        Returns True if valid, raises ValueError if invalid.
        """
        required = {
            "name": self.name,
            "location": self.location,
            "facility_status": self.facility_status,
        }
        missing = [k for k, v in required.items() if not v]
        if missing:
            raise ValueError(f"Missing required fields: {', '.join(missing)}")

        if not isinstance(self.facility_status, FacilityStatus):
            raise ValueError(
                f"facility_status must be a FacilityStatus enum value, "
                f"got {type(self.facility_status)}"
            )
        if not isinstance(self.access_type, AccessType):
            raise ValueError(
                f"access_type must be an AccessType enum value, "
                f"got {type(self.access_type)}"
            )
        return True

    @classmethod
    def from_toml(cls, filepath: str) -> "ManufacturingFacility":
        """Load a ManufacturingFacility from a TOML file"""
        import tomli

        with open(filepath, "rb") as f:
            data = tomli.load(f)

        return cls.from_dict(data)

    def to_toml(self, filepath: str) -> None:
        """Save the facility to a TOML file"""
        import tomli_w

        with open(filepath, "wb") as f:
            tomli_w.dump(self.to_dict(), f)

    def has_process(self, process_name: str) -> bool:
        """Check if the facility supports a given manufacturing process."""
        from ..taxonomy import taxonomy

        req_id = taxonomy.normalize(process_name)

        for process_url in self.manufacturing_processes:
            if req_id:
                cap_id = taxonomy.normalize(process_url)
                if cap_id and (
                    req_id == cap_id or req_id in (taxonomy.get_ancestors(cap_id) or [])
                ):
                    return True
            if process_name.lower() in process_url.lower():
                return True

        process_lower = process_name.lower()
        for item in self.equipment:
            if process_lower in item.equipment_type.lower():
                return True
            if process_lower in item.manufacturing_process.lower():
                return True

        return False

    def to_spaceapi_json(self) -> Dict:
        """Serialize to a SpaceAPI v15 document for Maps of Making ingestion.

        This is what a workshop publishes outward: MoM polls the URL serving
        this document and renders the facility as a live pin. Two things about
        it are deliberate.

        **Capabilities go in ``knowsAbout``.** MoM builds its specialty filter
        chips from that key; ``ext_fablab.capabilities`` is carried alongside
        for losslessness but nothing reads it. Emitting process detail only
        under ``ext_fablab`` would put the facility on the map untagged, which
        discards the one thing OHM knows that a directory does not.

        **No street address and no contact details.** MoM needs only a name and
        coordinates; everything else is optional. Publishing here copies the
        record into a store we do not control, so it carries less than our own
        API does, not more — and ``location`` is a single disclosure group, so
        a profile cannot presently keep coordinates while withholding the
        street (see docs-site/docs/guides/who-can-see-your-data.md). The
        country code is included because it is coarser than the coordinates
        already being published.

        That choice fixes the document at MoM's ``mom:card`` tier — pin plus
        full detail card — and deliberately not ``spaceapi:compatible``, which
        additionally requires ``logo`` and ``contact``. So ``api_compatibility``
        is *not* emitted: it declares conformance to the SpaceAPI v15 schema,
        that schema requires both of those keys, and a consumer such as
        mapall.space would be entitled to believe the declaration.
        """
        from ..matching.facility_offer import effective_processes, facility_offer
        from ..utils.country_names import country_code

        doc: Dict = {
            "space": self.name,
            # SpaceAPI `state.open` is the dynamic "is the door open right
            # now"; OHM has no realtime signal, and null is the honest answer.
            # The long-term lifecycle that facility_status actually describes
            # is a different field, which is why MoM separates the two.
            "state": {"open": None},
            "mom:operationalState": _MOM_OPERATIONAL_STATE.get(
                self.facility_status, "dormant"
            ),
        }

        coords = self.location.coordinates()
        if coords:
            location: Dict = {"lat": coords.latitude, "lon": coords.longitude}
            address = self.location.address
            code = country_code(
                (address.country if address else None) or self.location.country
            )
            if code:
                location["country_code"] = code
            doc["location"] = location
            # OKW gps_coordinates are the record's own decimal degrees, not a
            # city centroid we geocoded, so MoM can plot them as given.
            doc["mom:geolocationFidelity"] = "exact"

        # Same derivation as the unified network projection
        # (okw_service._local_facility_to_space), so the pin MoM draws and the
        # pin we draw cannot disagree about who to contact.
        website = getattr(self.owner, "website", None)
        if website:
            doc["url"] = website

        if self.description:
            doc["description"] = self.description

        if self.opening_hours:
            doc["opening_hours"] = self.opening_hours

        tags = [cid.replace("_", "-") for cid in effective_processes(self)]
        if tags:
            doc["knowsAbout"] = tags
        offer = facility_offer(self)
        capabilities = [
            *offer.declared,
            *(machine.manufacturing_process for machine in offer.machines),
            *offer.loose,
        ]
        if capabilities:
            doc["ext_fablab"] = {"capabilities": list(dict.fromkeys(capabilities))}

        return doc
