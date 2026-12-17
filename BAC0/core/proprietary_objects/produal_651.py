# Produal https://produal-pim.rockon.io/rockon/api/v1/int/extmedia/openFile/01TGWJBKHN5NJ7WCUCEBD3WTAZWWYXGYKY
"""
Custom Objects and Properties
"""

from bacpypes3.basetypes import PropertyIdentifier
from bacpypes3.debugging import ModuleLogger
from bacpypes3.object import Object as _Object
from bacpypes3.primitivedata import (
    ObjectType,
    Real,
    Unsigned,
)
from bacpypes3.vendor import VendorInfo, get_vendor_info

# some debugging
_debug = 0
_log = ModuleLogger(globals())


# this vendor identifier reference is used when registering custom classes
_vendor_id = 651
_vendor_name = "SyxthSense Ltd"


class ProprietaryObjectType(ObjectType):
    """
    This is a list of the object type enumerations for proprietary object types,
    see Clause 23.4.1.
    """

    CONFIG = 128


class ProprietaryPropertyIdentifier(PropertyIdentifier):
    """
    This is a list of the property identifiers that are used in custom object
    types or are used in custom properties of standard types.
    """

    NOMINAL_SETPOINT = 40100
    SETPOINT_UNIT = 40101
    SENSOR3_SOURCE = 40102
    MINIMUM_SETPOINT = 40104
    MAXIMUM_SETPOINT = 40105


# the vendor information must exist before the object classes are defined
try:
    _produal_651 = VendorInfo(
        _vendor_id, ProprietaryObjectType, ProprietaryPropertyIdentifier
    )
except RuntimeError:
    # module already imported (or vendor info already defined)
    _produal_651 = get_vendor_info(_vendor_id)


class Config(_Object):
    """
    This is a proprietary object type.
    """

    objectType = ProprietaryObjectType("CONFIG")

    NOMINAL_SETPOINT: Real
    SETPOINT_UNIT: Unsigned
    SENSOR3_SOURCE: Unsigned
    MINIMUM_SETPOINT: Real
    MAXIMUM_SETPOINT: Real
