"""Match allocated NVIDIA CUDA IDs to LightGBM OpenCL device indices by PCI bus."""

import ctypes as C
import subprocess


def opencl_mapping(allocated_ids):
    library = C.CDLL("libOpenCL.so.1")
    count = C.c_uint()
    if library.clGetPlatformIDs(0, None, C.byref(count)):
        raise RuntimeError("No OpenCL platform available")
    platforms = (C.c_void_p * count.value)()
    library.clGetPlatformIDs(count, platforms, None)
    by_bus = {}
    for platform_id, platform in enumerate(platforms):
        number = C.c_uint()
        if library.clGetDeviceIDs(
            C.c_void_p(platform), C.c_ulong(4), 0, None, C.byref(number)
        ):
            continue
        devices = (C.c_void_p * number.value)()
        library.clGetDeviceIDs(
            C.c_void_p(platform), C.c_ulong(4), number, devices, None
        )
        for device_id, device in enumerate(devices):
            bus = C.c_uint()
            status = library.clGetDeviceInfo(
                C.c_void_p(device), 0x4008, C.sizeof(bus), C.byref(bus), None
            )
            if status:
                raise RuntimeError("Cannot safely map OpenCL GPU to NVIDIA PCI bus")
            if bus.value in by_bus:
                raise RuntimeError("Ambiguous GPU PCI bus mapping")
            by_bus[bus.value] = {"platform": platform_id, "device": device_id}
    rows = subprocess.check_output(
        ["nvidia-smi", "--query-gpu=index,uuid,pci.bus_id", "--format=csv,noheader"],
        text=True,
    )
    nvidia = {}
    for row in rows.splitlines():
        index, uuid, address = [part.strip() for part in row.split(",")]
        device = by_bus.get(int(address.split(":")[-2], 16))
        if device is not None:
            nvidia[index] = device
            nvidia[uuid] = device
    if any(identity not in nvidia for identity in allocated_ids):
        raise RuntimeError("An allocated GPU has no verified OpenCL device mapping")
    return {identity: nvidia[identity] for identity in allocated_ids}
