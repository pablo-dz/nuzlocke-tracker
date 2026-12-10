-- Replay the capture from the reference mid-battle checkpoint.
return function(frame, retry, finished, button)
    local bag_frame = retry and 480 or 455
    if frame < 240 and frame % 16 < 3
        or frame >= bag_frame + 32 and frame < bag_frame + 36
        or frame >= bag_frame + 168 and not finished and frame % 18 < 3 then
        return button.A
    end
    if frame >= bag_frame and frame < bag_frame + 4
        or frame >= bag_frame + 115 and frame < bag_frame + 121 then
        return button.RIGHT
    end
end
