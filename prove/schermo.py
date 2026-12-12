"""Solo per le prove su GitHub: porta lo schermo virtuale alla risoluzione più grande disponibile (max 1920x1080)."""
import ctypes

class DEVMODE(ctypes.Structure):
    _fields_ = [("dmDeviceName", ctypes.c_wchar * 32), ("dmSpecVersion", ctypes.c_ushort),
                ("dmDriverVersion", ctypes.c_ushort), ("dmSize", ctypes.c_ushort),
                ("dmDriverExtra", ctypes.c_ushort), ("dmFields", ctypes.c_ulong),
                ("dmPositionX", ctypes.c_long), ("dmPositionY", ctypes.c_long),
                ("dmDisplayOrientation", ctypes.c_ulong), ("dmDisplayFixedOutput", ctypes.c_ulong),
                ("dmColor", ctypes.c_short), ("dmDuplex", ctypes.c_short), ("dmYResolution", ctypes.c_short),
                ("dmTTOption", ctypes.c_short), ("dmCollate", ctypes.c_short), ("dmFormName", ctypes.c_wchar * 32),
                ("dmLogPixels", ctypes.c_ushort), ("dmBitsPerPel", ctypes.c_ulong), ("dmPelsWidth", ctypes.c_ulong),
                ("dmPelsHeight", ctypes.c_ulong), ("dmDisplayFlags", ctypes.c_ulong),
                ("dmDisplayFrequency", ctypes.c_ulong)] + [("_r%d" % i, ctypes.c_ulong) for i in range(8)]

u32 = ctypes.windll.user32
modi, j = [], 0
m = DEVMODE(dmSize=ctypes.sizeof(DEVMODE))
while u32.EnumDisplaySettingsW(None, j, ctypes.byref(m)):
    modi.append((m.dmPelsWidth, m.dmPelsHeight))
    j += 1
print("modi:", sorted(set(modi)))
adatti = [x for x in set(modi) if x[0] <= 1920 and x[1] <= 1080]
if adatti:
    w, h = max(adatti, key=lambda x: x[0] * x[1])
    dm = DEVMODE(dmSize=ctypes.sizeof(DEVMODE))
    u32.EnumDisplaySettingsW(None, -1, ctypes.byref(dm))
    dm.dmPelsWidth, dm.dmPelsHeight, dm.dmFields = w, h, 0x00080000 | 0x00100000
    print("cambio a", w, h, "->", u32.ChangeDisplaySettingsW(ctypes.byref(dm), 0))
