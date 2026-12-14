' NEXUS intro: scanline assembly. Every segment of every letter streams in from the left or right
' (alternating per scanline), decelerates with an exponential ease and locks into place; when a
' letter is complete it crossfades into the crisp glowing glyph. All motion runs in one Animation.
sub init()
    m.started = false
    raw = ReadAsciiFile("pkg:/data/intro.json")
    d = ParseJson(raw)
    m.T = 7.0
    m.anim = m.top.findNode("anim")
    stops = [2.1, 2.7, 3.3, 3.9, 4.5]
    final = 4.6
    if d <> invalid then
        m.T = d.duration
        stops = d.stops
        final = d.final
        buildSegments(d)
        buildAmbient(d.ambient)
    end if

    tag = m.top.findNode("tag")
    tag.font = "font:MediumSystemFont"
    tag.font.size = 19                                  ' +20% (was 16)

    for k = 0 to 4
        a = stops[k] + 0.02
        setKeys("o" + k.ToStr(), [0, a / m.T, (a + 0.22) / m.T, 1.0], [0, 0, 1, 1])
    end for
    f = final / m.T
    ' underline sweep (centre -> full width); the title stays fixed in place (no push-in)
    setKeys("lineW", [0, f, f + 0.07, 1.0], [0, 0, 870, 870])
    setKeys("lineT", [0, f, f + 0.07, 1.0], [[640, 447], [640, 447], [205, 447], [205, 447]])
    setKeys("tagO", [0, f + 0.035, f + 0.135, 1.0], [0, 0, 1, 1])
    setKeys("flashO", [0, f - 0.002, f + 0.005, f + 0.045, 1.0], [0, 0, 0.32, 0, 0])
    setKeys("fadeO", [0, 0.93, 1.0], [0, 0, 1])
    buildHeart(stops[4] + 0.25)

    m.anim.observeField("state", "onAnimState")
    m.sfx = m.top.findNode("sfx")
    m.fallback = m.top.findNode("fallback")
    m.top.setFocus(true)
    startVideo()
end sub

' ---- the pre-rendered cloud intro, streamed from the CDN (too big for the package)
sub startVideo()
    m.mode = "video"
    m.vid = m.top.findNode("vid")
    m.vidBg = m.top.findNode("vidBg")
    for each f in ["retrievingBar", "bufferingBar"]
        bar = m.vid[f]
        if bar <> invalid then bar.visible = false
    end for
    c = CreateObject("roSGNode", "ContentNode")
    c.url = m.global.cdn + "/media/intro/nexus-intro.mp4?v=1"
    c.streamFormat = "mp4"
    m.vid.content = c
    m.vid.observeField("state", "onVideoState")
    m.vidTimeout = m.top.findNode("vidTimeout")
    m.vidTimeout.observeField("fire", "onVideoTimeout")
    m.vidTimeout.control = "start"
    m.vid.control = "play"
end sub

sub onVideoState()
    st = m.vid.state
    if m.mode <> "video" then return
    if st = "playing" then
        m.vidTimeout.control = "stop"
        m.started = true
    else if st = "finished" then
        finish()
    else if st = "error" then
        print "SplashIntro: intro video failed ("; m.vid.errorMsg; "), playing the built-in intro"
        startAnimation()
    end if
end sub

sub onVideoTimeout()
    if m.mode = "video" and m.vid.state <> "playing" then
        print "SplashIntro: intro video didn't start in time, playing the built-in intro"
        startAnimation()
    end if
end sub

' ---- fallback: the built-in scanline animation with the score
sub startAnimation()
    m.mode = "anim"
    if m.vid <> invalid then
        m.vid.unobserveField("state")
        m.vid.control = "stop"
        m.vid.visible = false
    end if
    m.vidBg.visible = false
    m.started = false
    m.sfx.observeField("loadStatus", "onSoundLoad")
    m.fallback.observeField("fire", "begin")
    m.fallback.control = "start"
    if m.sfx.loadStatus = "ready" then begin()
end sub

function easeOutExpo(p as Float) as Float
    if p >= 1 then return 1.0
    return 1.0 - (2 ^ (-10 * p))
end function

function easeOutCubic(p as Float) as Float
    q = 1.0 - p
    return 1.0 - q * q * q
end function

sub addInterp(kind as String, target as String, keys as Object, values as Object)
    it = m.anim.createChild(kind)
    it.fieldToInterp = target
    it.key = keys
    it.keyValue = values
end sub

' seg row: [letter, x, y, w, h, dir, start, arrive, dist, streak]
sub buildSegments(d as Object)
    holder = m.top.findNode("segs")
    T = m.T
    travel = d.travel
    samples = [0.0, 0.06, 0.14, 0.25, 0.4, 0.6, 1.0]
    for i = 0 to d.segs.Count() - 1
        s = d.segs[i]
        letter = Int(s[0])
        x = s[1]
        y = s[2]
        w = s[3]
        h = s[4]
        dir = s[5]
        st = s[6]
        arr = s[7]
        dist = s[8]
        trailLen = Int(520 * s[9])
        g = holder.createChild("Group")
        g.id = "sg" + i.ToStr()
        g.opacity = 0
        g.translation = [x + dir * dist, y]
        tr = g.createChild("Poster")
        tr.id = "st" + i.ToStr()
        tr.height = h - 2
        tr.width = trailLen
        tr.loadDisplayMode = "scaleToFill"
        if dir < 0 then
            tr.uri = "pkg:/images/trail-l.png"           ' arriving from the left: streak trails behind on the left
            tr.translation = [-trailLen, 1]
        else
            tr.uri = "pkg:/images/trail-r.png"
            tr.translation = [w, 1]
        end if
        body = g.createChild("Rectangle")
        body.translation = [0, 0.5]
        body.width = w
        body.height = h - 1
        body.color = "0xF4F8FFFF"

        ' position: exponential deceleration into place
        keys = [0.0]
        vals = [[x + dir * dist, y]]
        for each p in samples
            keys.Push((st + p * travel) / T)
            vals.Push([x + dir * (1 - easeOutExpo(p)) * dist, y])
        end for
        keys.Push(1.0)
        vals.Push([x, y])
        addInterp("Vector2DFieldInterpolator", g.id + ".translation", keys, vals)
        ' visibility: appear at launch, disappear as the crisp glyph fades in
        settle = d.stops[letter] + 0.02
        addInterp("FloatFieldInterpolator", g.id + ".opacity", [0, (st - 0.001) / T, st / T, settle / T, (settle + 0.22) / T, 1.0], [0, 0, 1, 1, 0, 0])
        ' streak fades out as the segment slows down
        addInterp("FloatFieldInterpolator", tr.id + ".opacity", [0, st / T, (st + 0.3 * travel) / T, arr / T, 1.0], [1, 1, 0.45, 0, 0])
    end for
end sub

' ambient data lines crossing the screen while the title builds: [t0, life, y, len]
sub buildAmbient(list as Object)
    holder = m.top.findNode("amb")
    T = m.T
    for i = 0 to list.Count() - 1
        a = list[i]
        t0 = a[0]
        life = a[1]
        y = a[2]
        ln = a[3]
        fromLeft = (i MOD 2 = 0)
        p = holder.createChild("Poster")
        p.id = "am" + i.ToStr()
        p.width = ln
        p.height = 2
        p.opacity = 0
        p.loadDisplayMode = "scaleToFill"
        keys = [0.0]
        vals = []
        if fromLeft then
            p.uri = "pkg:/images/trail-l.png"
            vals.Push([-ln, y])
        else
            p.uri = "pkg:/images/trail-r.png"
            vals.Push([1280, y])
        end if
        for each q in [0.0, 0.25, 0.5, 0.75, 1.0]
            keys.Push((t0 + q * life) / T)
            e = easeOutCubic(q)
            if fromLeft then
                vals.Push([-ln + (1280 + ln) * e, y])
            else
                vals.Push([1280 - (1280 + ln) * e, y])
            end if
        end for
        keys.Push(1.0)
        vals.Push(vals[vals.Count() - 1])
        addInterp("Vector2DFieldInterpolator", p.id + ".translation", keys, vals)
        addInterp("FloatFieldInterpolator", p.id + ".opacity", [0, t0 / T, (t0 + life / 2) / T, (t0 + life) / T, 1.0], [0, 0, 0.35, 0, 0])
    end for
end sub

'' Little red heart that pops out of the top-right end of the final "S" just after it locks in
' (on the tutti), rises ~52 px with a slight drift, then bobs gently until the fade-out.
' Same motion as tools/intro_lines.swift (HEART=1), sampled every 50 ms.
sub buildHeart(t0 as Float)
    dur = m.T                             ' (BrightScript names are case-insensitive: keep apart from "tm")
    ax = 925 + 150 - 6.5                  ' S: x + width - stroke/2
    ay = 295 - 4
    kPos = [0.0, (t0 - 0.001) / dur]
    vPos = [[ax + 4, ay - 14], [ax + 4, ay - 14]]
    kSc = [0.0, (t0 - 0.001) / dur]
    vSc = [[0, 0], [0, 0]]
    kOp = [0.0, (t0 - 0.001) / dur, (t0 + 0.15) / dur, 1.0]
    vOp = [0, 0, 1, 1]
    tm = t0
    while tm <= dur + 0.001
        dt = tm - t0
        grow = easeOutCubic(clampF(dt / 0.3))
        pop = 1.0
        if dt < 0.35 then pop = 1.0 + 0.25 * Sin(3.14159265 * dt / 0.35) * (1 - dt / 0.35)
        rise = easeOutCubic(clampF(dt / 1.4)) * 52
        if dt > 1.4 then rise = rise + 3 * Sin((dt - 1.4) * 3.2)
        drift = 6 * Sin(dt * 2.4) * clampF(dt / 0.6)
        kPos.Push(clampF(tm / dur))
        vPos.Push([ax + 4 + drift, ay - 14 - rise])
        sc = grow * pop
        kSc.Push(clampF(tm / dur))
        vSc.Push([sc, sc])
        tm = tm + 0.05
    end while
    addInterp("Vector2DFieldInterpolator", "heartG.translation", kPos, vPos)
    addInterp("Vector2DFieldInterpolator", "heartS.scale", kSc, vSc)
    addInterp("FloatFieldInterpolator", "heartG.opacity", kOp, vOp)
end sub

function clampF(v as Float) as Float
    if v < 0 then return 0.0
    if v > 1 then return 1.0
    return v
end function

sub setKeys(id as String, keys as Object, values as Object)
    n = m.top.findNode(id)
    n.key = keys
    n.keyValue = values
end sub

sub onSoundLoad()
    if m.sfx.loadStatus = "ready" then begin()
end sub

sub begin()
    if m.started then return
    m.started = true
    m.sfx.control = "play"
    m.anim.control = "start"
end sub

sub onAnimState()
    if m.anim.state = "stopped" and m.started then finish()
end sub

sub finish()
    if m.top.done = true then return
    m.sfx.control = "stop"
    if m.vid <> invalid then
        m.vid.unobserveField("state")
        m.vid.control = "stop"
    end if
    m.top.done = true
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    if press and (key = "OK" or key = "back" or key = "play") then
        m.started = true
        m.mode = "skipped"
        m.anim.control = "stop"
        finish()
    end if
    return true
end function
