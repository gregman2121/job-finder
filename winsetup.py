"""Windows side of the setup wizard: the user environment variable for the Gemini key and the daily
scheduled task. Kept apart from dashboard.py so it can be tested without Flask and swapped out in tests."""
import os


def set_user_env(name, value):
    """Save a user environment variable (HKCU\\Environment, like setx) and tell running programs it changed,
    so new windows and the daily task see it. Also set it for this running dashboard."""
    import ctypes
    import winreg  # Windows only: raises ImportError (an OSError cousin) elsewhere
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)
    result = ctypes.c_ulong()
    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x1A, 0, "Environment", 2, 5000, ctypes.byref(result))
    os.environ[name] = value
