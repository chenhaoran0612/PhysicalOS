"""Keep a helper process out of the macOS Dock (docs/SIM_REALISM.md, "No Dock icon").

The processes that draw simulation pictures (``mujoco_tool view`` and ``check``) have no window: they write
``frame.png`` / ``preview.png`` and the console's page shows it. But on macOS the physically based renderer
makes its process an application with the first picture it draws, and an application that said nothing
about itself gets a Dock icon and a place in the application switcher — one Python rocket per simulated
robot (seen 2026-12-03).

A process that says, before it draws, that it is no such application stays out of both. Drawing off-screen
is not affected. Only the standard library is used: the packaged backend carries no Objective-C bridge.
"""
import ctypes
import ctypes.util
import sys

NO_DOCK_NO_WINDOWS = 2          # NSApplicationActivationPolicyProhibited
OBJC = '/usr/lib/libobjc.A.dylib'                                   # where they are when the search finds nothing
APPKIT = '/System/Library/Frameworks/AppKit.framework/AppKit'       # (a packaged backend)


def stay_out_of_the_dock():
    """Call first thing in a process that draws without a window. Says whether macOS agreed; on another system,
    or on a Mac where it cannot be asked, nothing happens and the answer is no — the pictures are drawn all the same."""
    if sys.platform != 'darwin':
        return False
    try:
        objc = ctypes.CDLL(ctypes.util.find_library('objc') or OBJC)
        ctypes.CDLL(ctypes.util.find_library('AppKit') or APPKIT)
        objc.objc_getClass.restype = ctypes.c_void_p
        objc.objc_getClass.argtypes = [ctypes.c_char_p]
        objc.sel_registerName.restype = ctypes.c_void_p
        objc.sel_registerName.argtypes = [ctypes.c_char_p]
        get = ctypes.cast(objc.objc_msgSend, ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p))
        put = ctypes.cast(objc.objc_msgSend, ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_long))
        application = get(objc.objc_getClass(b'NSApplication'), objc.sel_registerName(b'sharedApplication'))
        if not application:
            return False
        now = ctypes.cast(objc.objc_msgSend, ctypes.CFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p))
        if now(application, objc.sel_registerName(b'activationPolicy')) == NO_DOCK_NO_WINDOWS:
            return True                         # asked before: asking again is answered with no
        return bool(put(application, objc.sel_registerName(b'setActivationPolicy:'), NO_DOCK_NO_WINDOWS))
    except (OSError, AttributeError, TypeError, ValueError):
        return False
