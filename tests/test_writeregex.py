import pytest

from BAC0.core.io.Write import WriteProperty, write_pattern


@pytest.mark.parametrize(
    "req",
    [
        "303:5 binaryOutput:2132 presentValue inactive - 8",
        "192.168.1.149 binaryOutput:2132 presentValue inactive - 8",
        "192.168.1.149 binaryOutput:2132 presentValue 0.1 - 8",
        "192.168.1.149 binaryOutput 2132 presentValue 0.1234 - 8",
        "303:5 analogInput 1095 presentValue 15.3 - 8"
        "303:5 binaryOutput 2132 presentValue inactive - 8",
        "303:5 @obj_142:2132 presentValue inactive - 8",
        "303:5 @obj_142:2132 @prop_345 inactive - 8",
        "303:5 @obj_142:2132 @prop_345 inactive",
        "303:5 binaryInput:1095 presentValue active",
        "303:5 analog-input 1095 presentValue 10.3",
        "303:5 analogInput:1095 presentValue 15.3",
        # "303:5 analogInput:1095",
        # "303:5 analog-input:1095",
        "303:5 analog-input 1095",
    ],
)
@pytest.mark.asyncio
async def test_pattern(network_and_devices, req):
    # async for resources in network_and_devices:
    # loop, bacnet, device_app, device30_app, test_device, test_device_30 = resources
    match = write_pattern.search(req)
    assert match is not None, f"Pattern did not match for request: {req}"
    address = match.group("address")
    objId = match.group("objId")
    prop_id = match.group("propId")
    value = match.group("value")
    indx = match.group("indx") #noqa F841
    priority = match.group("priority") #noqa F841
    assert address is not None, "Address not found"
    assert objId is not None, "Object ID not found"
    assert prop_id is not None, "Property ID not found"
    assert value is not None, "Value not found"


@pytest.mark.parametrize(
    "req,expected_value,expected_priority",
    [
        # str(float) uses scientific notation for small/large values;
        # Point.write() interpolates the value into the request string.
        ("192.168.1.10 analogValue:1 presentValue 1e-05 - 16", "1e-05", 16),
        ("192.168.1.10 analogValue:1 presentValue 2.5e2 - 8", "2.5e2", 8),
        ("192.168.1.10 analogValue:1 presentValue -1.5E+3 - 8", "-1.5E+3", 8),
        ("192.168.1.10 analogValue:1 presentValue 100 - 8", "100", 8),
        ("192.168.1.10 analogValue:1 presentValue -0.5 - 8", "-0.5", 8),
        ("192.168.1.10 analogValue:1 presentValue .5 - 8", ".5", 8),
        ("303:5 binaryOutput:2132 presentValue inactive - 8", "inactive", 8),
        ("192.168.1.10 analogValue:1 outOfService True", "True", None),
        # Character-string values may start with digits.
        ("192.168.1.10 analogValue:1 description 123abc - 8", "123abc", 8),
        ("192.168.1.10 analogValue:1 description abc. - 8", "abc.", 8),
    ],
)
def test_parse_wp_args_scientific_notation(req, expected_value, expected_priority):
    _, _, _, _, value, priority, indx = WriteProperty._parse_wp_args(req)
    assert value == expected_value
    assert priority == expected_priority
    assert indx is None


@pytest.mark.parametrize(
    "req",
    [
        # BACnet priorities are 1-16; 17 must not be truncated to 1
        # and 0 must not be accepted.
        "192.168.1.10 analogValue:1 presentValue 100 - 17",
        "192.168.1.10 analogValue:1 presentValue 100 - 0",
    ],
)
def test_parse_wp_args_rejects_out_of_range_priority(req):
    with pytest.raises(ValueError):
        WriteProperty._parse_wp_args(req)


def test_parse_wp_args_array_index():
    _, _, _, _, value, priority, indx = WriteProperty._parse_wp_args(
        "192.168.1.10 analogValue:1 presentValue 100 3 8"
    )
    assert (value, priority, indx) == ("100", 8, 3)
