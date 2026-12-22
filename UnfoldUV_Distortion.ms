/*
    Unfold UV - UV Distortion Analysis
    ----------------------------------
    Measures how far the 3D -> UV map departs from an isometry, per face, and
    shows the artist where. This is the feature Maya's UV editor has and this
    toolset does not: artists trust an unwrapper when they can SEE where it went
    wrong, and a single "max stretch = 120" tells nobody which faces to fix.

    Method
    ------
    For each triangle, build the 2x2 Jacobian J of the map from an isometric
    frame in the triangle's own plane to its UV coordinates, and take its
    singular values s1 >= s2:

        area ratio   = s1 * s2        (>1 stretched, <1 compressed)
        shear        = s1 / s2        (1 = conformal, no angle change)
        stretch      = max(s1, 1/s2)  (1 = isometric)

    Every value is divided by the atlas's optimal uniform scale first, so a
    correct unwrap reads 1.0 whatever size it was packed to. Without that
    normalization a small shell reports enormous distortion for no reason.

    This is the same computation as tests/measure_uv.py in this repository, which
    was validated against reference geometry: a known-good reference OBJ measured
    mean stretch 1.098, and a known-bad one measured 57.55 with 2,631 flipped
    triangles. The MAXScript below mirrors that math.

    NOTE: this file has not been executed inside 3ds Max. The algorithm is
    verified by its Python twin; the MAXScript bindings need a run in Max.

    Entry points
    ------------
        UnfoldUV_DistortionReport()        -- measure and print a summary
        UnfoldUV_SelectWorstFaces count:20 -- select the 20 worst faces
        UnfoldUV_DistortionColors()        -- write viewport vertex colours
        UnfoldUV_DistortionClear()         -- remove the colour display
*/

global UnfoldUV_DistortionReport
global UnfoldUV_SelectWorstFaces
global UnfoldUV_DistortionColors
global UnfoldUV_DistortionClear
global UnfoldUV_DistortionData

-- ---------------------------------------------------------------- utilities
fn uvdGetUnwrap =
(
    local result = #(undefined, undefined)
    if selection.count == 1 do
    (
        local node = selection[1]
        local found = undefined
        for m in node.modifiers while found == undefined do
        (
            if (classOf m) == Unwrap_UVW do found = m
        )
        if found != undefined do result = #(found, node)
    )
    result
)

-- Singular values of a 2x2 matrix [[a,b],[c,d]], returned as #(s1, s2) with
-- s1 >= s2 >= 0. Derived from the eigenvalues of M^T M, which is symmetric, so
-- the closed form is exact and needs no iteration.
fn uvdSingularValues a b c d =
(
    local m11 = a*a + c*c
    local m22 = b*b + d*d
    local m12 = a*b + c*d
    local tr = m11 + m22
    local diff = m11 - m22
    local disc = sqrt (amax 0.0 (diff*diff + 4.0*m12*m12))
    local l1 = 0.5 * (tr + disc)
    local l2 = 0.5 * (tr - disc)
    local s1 = sqrt (amax 0.0 l1)
    -- sqrt(0.5*(tr-disc)) loses precision for nearly singular Jacobians.
    local s2 = if s1 > 1e-30 then ((abs (a*d - b*c)) / s1) else 0.0
    #(s1, s2)
)

/*  Measure every face.

    Returns #(faceStretch, faceAreaRatio, faceFlipped, stats) where the first
    three are arrays indexed by UV face, and stats is
    #(maxStretch, meanStretch, flippedFaces, areaOver2Pct, measuredFaces).
*/
fn uvdMeasure =
(
    local pair = uvdGetUnwrap()
    local uv = pair[1]
    local node = pair[2]
    if uv == undefined do return undefined

    local numFaces = 0
    try(numFaces = uv.numberPolygons())catch(numFaces = 0)
    if numFaces < 1 do return undefined

    -- 3D positions come from a snapshot so this works for any geometry type,
    -- not only Editable Poly.
    local tmesh = undefined
    try(tmesh = snapshotAsMesh node)catch(tmesh = undefined)
    if tmesh == undefined do return undefined

    local faceStretch = #()
    local faceArea = #()
    local faceFlip = #()
    faceStretch.count = numFaces
    faceArea.count = numFaces
    faceFlip.count = numFaces

    -- First pass: accumulate 3D and UV area so the global scale can be divided out.
    local sum3D = 0.0
    local sumUV = 0.0
    local triCache = #()

    for f = 1 to numFaces do
    (
        faceStretch[f] = 1.0
        faceArea[f] = 1.0
        faceFlip[f] = false

        local n = 0
        try(n = uv.numberPointsInFace f)catch(n = 0)
        if n >= 3 do
        (
            local gp = #()
            local tp = #()
            local ok = true
            for k = 1 to n do
            (
                local gi = 0
                local ti = 0
                try(gi = uv.getVertexGeomIndexFromFace f k)catch(gi = 0)
                try(ti = uv.getVertexIndexFromFace f k)catch(ti = 0)
                if gi < 1 or ti < 1 then ok = false
                else
                (
                    local p3 = undefined
                    local p2 = undefined
                    try(p3 = getVert tmesh gi)catch(p3 = undefined)
                    try(p2 = uv.getVertexPosition 0 ti)catch(p2 = undefined)
                    if p3 == undefined or p2 == undefined then ok = false
                    else
                    (
                        append gp p3
                        append tp p2
                    )
                )
            )

            if ok and gp.count == n do
            (
                local tris = #()
                for k = 2 to (n - 1) do
                (
                    local A3 = gp[1]
                    local B3 = gp[k]
                    local C3 = gp[k+1]
                    local A2 = tp[1]
                    local B2 = tp[k]
                    local C2 = tp[k+1]

                    local d1 = B3 - A3
                    local d2 = C3 - A3
                    local nrm = cross d1 d2
                    local twice = length nrm
                    if twice > 1e-12 do
                    (
                        local e1 = normalize d1
                        local e2 = normalize (cross (nrm / twice) e1)
                        -- 3D edge vectors in the triangle's own isometric frame
                        local a11 = dot d1 e1
                        local a21 = dot d1 e2
                        local a12 = dot d2 e1
                        local a22 = dot d2 e2
                        local det = a11*a22 - a12*a21
                        if (abs det) > 1e-12 do
                        (
                            local b11 = B2.x - A2.x
                            local b21 = B2.y - A2.y
                            local b12 = C2.x - A2.x
                            local b22 = C2.y - A2.y
                            local uvArea = 0.5 * (b11*b22 - b21*b12)
                            sum3D += 0.5 * twice
                            sumUV += abs uvArea
                            append tris #(a11,a21,a12,a22,det,b11,b21,b12,b22,0.5*twice,uvArea)
                        )
                    )
                )
                triCache[f] = tris
            )
        )
    )

    if sum3D <= 1e-12 do
    (
        try(delete tmesh)catch()
        return undefined
    )
    -- If all UVs collapse to a point, the global scale is undefined. Keep
    -- unit scaling so the collapsed faces are still reported as degenerate.
    local invScale = if sumUV > 1e-12 then (1.0 / (sqrt (sumUV / sum3D))) else 1.0

    local worst = 0.0
    local weighted = 0.0
    local weightSum = 0.0
    local flippedFaces = 0
    local areaOver2 = 0.0
    local measured = 0

    for f = 1 to numFaces do
    (
        local tris = triCache[f]
        if tris != undefined and tris.count > 0 do
        (
            local fWorst = 0.0
            local fArea = 0.0
            local fw = 0.0
            local flipped = false
            for t in tris do
            (
                local det = t[5]
                local i11 =  t[4]/det
                local i12 = -t[3]/det
                local i21 = -t[2]/det
                local i22 =  t[1]/det
                -- J = B * A^-1, scaled so an isometry is the identity
                local j11 = (t[6]*i11 + t[8]*i21) * invScale
                local j12 = (t[6]*i12 + t[8]*i22) * invScale
                local j21 = (t[7]*i11 + t[9]*i21) * invScale
                local j22 = (t[7]*i12 + t[9]*i22) * invScale

                if t[11] < 0.0 do flipped = true

                local sv = uvdSingularValues j11 j12 j21 j22
                local s1 = sv[1]
                local s2 = sv[2]
                local tri3 = t[10]
                -- A collapsed triangle has infinite stretch, never 1.0.
                -- A finite cap keeps reports and sorting usable in MAXScript.
                local st = if s2 <= 1e-9 then 1e9 else (amax s1 (1.0/s2))
                if st > fWorst do fWorst = st
                fArea += (s1*s2) * tri3
                fw += tri3
                weighted += st * tri3
                weightSum += tri3
                if st > 2.0 do areaOver2 += tri3
                if st > worst do worst = st
            )
            if fw > 1e-12 do
            (
                faceStretch[f] = fWorst
                faceArea[f] = fArea / fw
                faceFlip[f] = flipped
                if flipped do flippedFaces += 1
                measured += 1
            )
        )
    )

    try(delete tmesh)catch()

    local meanStretch = if weightSum > 1e-12 then (weighted / weightSum) else 0.0
    local pctOver2 = if weightSum > 1e-12 then (100.0 * areaOver2 / weightSum) else 0.0
    UnfoldUV_DistortionData = #(faceStretch, faceArea, faceFlip,
                                #(worst, meanStretch, flippedFaces, pctOver2, measured))
    UnfoldUV_DistortionData
)

-- ------------------------------------------------------------------ report
fn UnfoldUV_DistortionReport =
(
    local d = uvdMeasure()
    if d == undefined then
    (
        messageBox "Select one object with an Unwrap UVW modifier first." title:"UV Distortion"
        false
    )
    else
    (
        local s = d[4]
        local txt = "UV DISTORTION\n\n"
        txt += "Faces measured      : " + (s[5] as string) + "\n"
        txt += "Max stretch         : " + (formattedPrint s[1] format:".3f") + "\n"
        txt += "Mean stretch        : " + (formattedPrint s[2] format:".3f") + "   (area weighted)\n"
        txt += "Area over 2x stretch: " + (formattedPrint s[4] format:".1f") + " %\n"
        txt += "Reversed UV faces   : " + (s[3] as string) + "\n\n"
        txt += "1.000 is a perfect isometry. Values are scale invariant, so\n"
        txt += "packing the atlas smaller does not change them.\n\n"
        if s[3] > 0 do txt += "Reversed orientation can be intentional (mirrored islands). It does not prove UV overlap.\n"
        if s[1] > 4.0 do txt += "Max stretch above 4 usually means a missing seam.\n"
        messageBox txt title:"UV Distortion"
        format "UV distortion: max=% mean=% flipped=% areaOver2=%%\n" \
            s[1] s[2] s[3] s[4]
        true
    )
)

-- ---------------------------------------------------- select worst UV faces
fn UnfoldUV_SelectWorstFaces count:20 =
(
    -- Recompute after every UV edit: a cached distortion list becomes stale.
    local d = uvdMeasure()
    if d == undefined then false
    else
    (
        local pair = uvdGetUnwrap()
        local uv = pair[1]
        if uv == undefined then false
        else
        (
            local stretch = d[1]
            local order = #()
            for f = 1 to stretch.count do append order #(stretch[f], f)
            qsort order (fn cmpDesc a b = (if a[1] < b[1] then 1 else if a[1] > b[1] then -1 else 0))
            local sel = #{}
            local take = amin count order.count
            for i = 1 to take do sel[order[i][2]] = true
            try
            (
                uv.setTVSubObjectMode 3
                uv.selectFaces sel
                uv.updateMap()
                uv.invalidateView()
            )
            catch()
            format "Selected % worst faces (stretch % down to %)\n" \
                take (if order.count > 0 then order[1][1] else 0) \
                (if take > 0 then order[take][1] else 0)
            true
        )
    )
)

-- ------------------------------------------------- viewport colour display
/*  Blue   : compressed   (UV smaller than the surface)
    Green  : near uniform
    Yellow : moderate stretch
    Red    : severe stretch
    Magenta: reversed UV orientation (may be intentionally mirrored)

    Colour comes from the measured area ratio, never from island size.
*/
fn uvdRamp ratio flipped =
(
    if flipped then color 255 0 255
    else
    (
        local r = ratio
        if r < 0.001 do r = 0.001
        if r < 1.0 then
        (
            -- compressed: blue at 0.25x and below, blending to green at 1.0
            local t = (r - 0.25) / 0.75
            if t < 0.0 do t = 0.0
            if t > 1.0 do t = 1.0
            color (0) (60 + 195*t) (255 - 155*t)
        )
        else if r <= 2.0 then
        (
            -- green to yellow across 1x..2x
            local t = (r - 1.0)
            color (255*t) (255) (100 - 100*t)
        )
        else
        (
            -- yellow to red across 2x..5x and beyond
            local t = (r - 2.0) / 3.0
            if t > 1.0 do t = 1.0
            color (255) (255 - 215*t) (0)
        )
    )
)

global UnfoldUV_DistortionPreviewStates
if UnfoldUV_DistortionPreviewStates == undefined do UnfoldUV_DistortionPreviewStates = #()

-- Experimental Max 2026/2027 viewport preview. Uses per-face paint state,
-- never polyop.setVertColor (which writes persistent mesh map-channel data).
fn UnfoldUV_DistortionColors =
(
    local d = uvdMeasure()
    if d == undefined then
    (
        messageBox "Select one object with an Unwrap UVW modifier first." title:"UV Distortion"
        return false
    )
    local pair = uvdGetUnwrap()
    local uv = pair[1]
    local node = pair[2]
    if node == undefined do return false

    -- Per-face VertexPaint indexing maps to mesh TRIANGLES. A polygonal
    -- n-gon stack may use a different index ordering; refuse to miscolor it.
    local tm = undefined
    try(tm = snapshotAsMesh node)catch(tm = undefined)
    local sameTopology = false
    if tm != undefined do
    (
        sameTopology = ((getNumFaces tm) == d[1].count)
        try(delete tm)catch()
    )
    if sameTopology do
    (
        for f = 1 to d[1].count while sameTopology do
        (
            try(if (uv.numberPointsInFace f) != 3 do sameTopology = false)
            catch(sameTopology = false)
        )
    )
    if not sameTopology then
    (
        messageBox "Viewport colours currently require a triangulated mesh with matching UV face order.\n\nThe distortion report and Select Worst Faces remain available." title:"UV Distortion"
        return false
    )

    local vp = undefined
    local created = false
    local applied = false
    local prevSub = subObjectLevel
    local oldShow = node.showVertexColors
    local oldType = node.vertexColorType
    local oldShaded = node.vertexColorsShaded

    undo "UV Distortion Preview" on
    (
        try
        (
            -- Applying paint while a subobject selection is active may
            -- silently mask many faces. Temporarily leave subobject mode.
            subObjectLevel = 0
            for m in node.modifiers while vp == undefined do
            (
                if (classOf m) == VertexPaint and m.name == "UV Distortion Preview" do vp = m
            )
            if vp == undefined do
            (
                vp = VertexPaint()
                vp.name = "UV Distortion Preview"
                vp.mapChannel = 0
                addModifier node vp
                created = true
                append UnfoldUV_DistortionPreviewStates #(node, oldShow, oldType, oldShaded)
            )
            local state = vp.AcquirePaintState node
            for f = 1 to d[2].count do
            (
                local c = uvdRamp d[2][f] d[3][f]
                state.SetFaceColor f [c.r/255.0, c.g/255.0, c.b/255.0, 1.0]
            )
            vp.ApplyPaintState node state
            vp.ReleasePaintState node state
            node.showVertexColors = true
            node.vertexColorType = #color
            node.vertexColorsShaded = true
            applied = true
        )
        catch
        (
            format "UV distortion preview failed: %\n" (getCurrentException())
            -- Never leave an empty new preview modifier after a failure.
            if created and vp != undefined do try(deleteModifier node vp)catch()
            applied = false
        )
    )
    try(subObjectLevel = prevSub)catch()
    try(redrawViews())catch()
    if not applied do messageBox "Preview failed without changing base mesh colours.\nUse the report and Select Worst Faces instead." title:"UV Distortion"
    applied
)

fn UnfoldUV_DistortionClear =
(
    local pair = uvdGetUnwrap()
    local node = pair[2]
    if node == undefined do return false
    local removed = false
    undo "Clear UV Distortion Preview" on
    (
        try
        (
            local victims = #()
            for m in node.modifiers do
            (
                if (classOf m) == VertexPaint and m.name == "UV Distortion Preview" do append victims m
            )
            for m in victims do (deleteModifier node m; removed = true)
            for j = UnfoldUV_DistortionPreviewStates.count to 1 by -1 do
            (
                local rec = UnfoldUV_DistortionPreviewStates[j]
                if rec[1] == node do
                (
                    node.showVertexColors = rec[2]
                    node.vertexColorType = rec[3]
                    node.vertexColorsShaded = rec[4]
                    deleteItem UnfoldUV_DistortionPreviewStates j
                )
            )
        )
        catch(format "UV distortion clear failed: %\n" (getCurrentException()))
    )
    try(redrawViews())catch()
    removed
)
