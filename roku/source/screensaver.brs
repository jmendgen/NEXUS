' Roku system screensaver: NEXUS "Racing Years" can be picked in the Roku's Settings > Theme > Screensavers.
' The Roku starts it after its own idle time (and closes it on any key); the photo set (1970s / 1980s / both)
' is the one chosen in NEXUS Settings.
sub RunScreenSaver()
    screen = CreateObject("roSGScreen")
    port = CreateObject("roMessagePort")
    screen.setMessagePort(port)
    cfg = LoadConfig()
    g = screen.getGlobalNode()
    g.addFields({ cdn: cfg.cdn })
    screen.CreateScene("ScreensaverScene")
    screen.show()
    while true
        msg = wait(0, port)
        if type(msg) = "roSGScreenEvent" and msg.isScreenClosed() then return
    end while
end sub
