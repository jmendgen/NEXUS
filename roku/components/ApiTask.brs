' Background HTTP + JSON for the NEXUS CDN API
sub init()
    m.top.functionName = "go"
end sub

sub go()
    xfer = CreateObject("roUrlTransfer")
    url = m.top.url
    q = m.top.query
    if q <> invalid and q.Count() > 0 then
        sep = "?"
        for each k in q
            url = url + sep + k + "=" + xfer.Escape(AnyToStr(q[k]))
            sep = "&"
        end for
    end if
    port = CreateObject("roMessagePort")
    xfer.SetMessagePort(port)
    xfer.SetUrl(url)
    xfer.RetainBodyOnError(true)
    xfer.AddHeader("Accept", "application/json")
    if LCase(Left(url, 5)) = "https" then
        xfer.SetCertificatesFile("common:/certs/ca-bundle.crt")
        xfer.InitClientCertificates()
    end if
    if m.top.method = "POST" then
        xfer.AddHeader("Content-Type", "application/json")
        ok = xfer.AsyncPostFromString(m.top.body)
    else
        ok = xfer.AsyncGetToString()
    end if
    msg = wait(15000, port)
    if type(msg) = "roUrlEvent" then
        code = msg.GetResponseCode()
        body = msg.GetString()
        j = invalid
        if body <> invalid and body <> "" then j = ParseJson(body)
        if code >= 200 and code < 300 and j <> invalid and type(j) = "roAssociativeArray" then
            m.top.response = j
        else
            text = "HTTP " + code.ToStr()
            if j <> invalid and type(j) = "roAssociativeArray" and j.error <> invalid then text = j.error
            if code < 0 then text = msg.GetFailureReason()
            m.top.response = { error: text, code: code }
        end if
    else
        xfer.AsyncCancel()
        m.top.response = { error: "Timed out contacting the NEXUS CDN at " + m.global.cdn, code: -1 }
    end if
end sub
