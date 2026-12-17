# Produal https://produal-pim.rockon.io/rockon/api/v1/int/extmedia/openFile/01TGWJBKHN5NJ7WCUCEBD3WTAZWWYXGYKY
"""
Custom Objects and Properties
"""

from bacpypes3.basetypes import PropertyIdentifier
from bacpypes3.debugging import ModuleLogger
from bacpypes3.object import Object as _Object
from bacpypes3.primitivedata import ObjectType, Unsigned
from bacpypes3.vendor import VendorInfo, get_vendor_info

# some debugging
_debug = 0
_log = ModuleLogger(globals())


# this vendor identifier reference is used when registering custom classes
_vendor_id = 783
_vendor_name = "Produal Oy"


class ProprietaryObjectType(ObjectType):
    """
    This is a list of the object type enumerations for proprietary object types,
    see Clause 23.4.1.
    """

    CONFIG1 = 128
    # The previous version of this module also gave CONFIG2 the value 128.
    # A BACnet object type can map to one class only, so both names point to
    # the same object type and Config2 is an alias of Config1.
    CONFIG2 = 128


class ProprietaryPropertyIdentifier(PropertyIdentifier):
    """
    This is a list of the property identifiers that are used in custom object
    types or are used in custom properties of standard types.
    """

    # TEMPSP_LL, TEMPSP_HL and NMBHTGSTAGES were listed in the previous version
    # of this module without an identifier number: add them here (and in
    # Config1) once their numbers are confirmed from the Produal documentation.
    LOCK_MODE = 40155
    LOCK_PWD = 40156
    BOOST_TRGT = 40158


# the vendor information must exist before the object classes are defined
try:
    _produal_783 = VendorInfo(
        _vendor_id, ProprietaryObjectType, ProprietaryPropertyIdentifier
    )
except RuntimeError:
    # module already imported (or vendor info already defined)
    _produal_783 = get_vendor_info(_vendor_id)


class Config1(_Object):
    """
    This is a proprietary object type (object type 128).
    """

    objectType = ProprietaryObjectType("CONFIG1")

    LOCK_MODE: Unsigned
    LOCK_PWD: Unsigned
    BOOST_TRGT: Unsigned


Config2 = Config1
