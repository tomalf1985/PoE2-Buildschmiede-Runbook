#Requires AutoHotkey v2.0
#SingleInstance Ignore

; This exits only the hotkey script.
^!F12 Up::ExitApp()

#HotIf WinActive("Path of Exile 2")
^WheelUp::Send "{Left}"
^WheelDown::Send "{Right}"

; Start with the chat closed. Uses the in-game command only.
F1 Up:: {
    hwnd := WinActive("Path of Exile 2")
    if !hwnd
        return
    Send "{Enter}"
    Sleep 100
    if !WinActive("ahk_id " hwnd)
        return
    SendText "/exit"
    if WinActive("ahk_id " hwnd)
        Send "{Enter}"
}
#HotIf
