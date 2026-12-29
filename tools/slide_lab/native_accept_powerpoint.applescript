-- The caller passes only the absolute path of a unique, disposable copy.
on run argv
    set actionName to item 1 of argv
    tell application id "com.microsoft.Powerpoint"
        with timeout of 25 seconds
            if actionName is "state" then return {frontmost, count of presentations, count of slide show windows}
            set copyPath to item 2 of argv
            set copyName to item 3 of argv
            if copyName does not start with "af-check-" then error number -1700
            set targetDoc to presentation named copyName
            if not (exists targetDoc) then return "not-loaded"
            set actualName to full name of targetDoc
            if actualName is not copyPath and actualName is not ((POSIX file copyPath) as text) then error number -1728
            if actionName is "close" then
                close targetDoc saving no
                return "closed"
            end if
            if frontmost or (count of slide show windows) > 0 then error number -128
            if actionName is "measure" then
                set pageIndex to (item 5 of argv) as integer
                set shapeIndex to (item 6 of argv) as integer
                set boxShape to shape shapeIndex of slide pageIndex of targetDoc
                set testRange to text range of text frame of boxShape
                set lineCount to count of lines of testRange
                set boxWidth to width of boxShape
                set renderedHeight to bounds height of testRange
                set renderedWidth to bounds width of testRange
                return {lineCount, round boxWidth, round renderedHeight, round renderedWidth}
            end if
            set pageCount to count of slides of targetDoc
            set objectCount to 0
            repeat with i from 1 to pageCount
                set objectCount to objectCount + (count of shapes of slide i of targetDoc)
            end repeat
            set textIndex to (item 4 of argv) as integer
            set titleFrame to text frame of shape textIndex of slide 1 of targetDoc
            set checkMark to "[AF]"
            if actionName is "inspect" then
                return {pageCount, objectCount, (content of text range of titleFrame starts with checkMark), (read only of targetDoc)}
            else if actionName is "edit" then
                set content of text range of titleFrame to checkMark & (content of text range of titleFrame)
                save targetDoc
                return "saved"
            else if actionName is "pdf" then
                set exportPath to item 5 of argv
                if exportPath is not (copyPath & ".pdf") then error number -1700
                save targetDoc in (POSIX file exportPath) as save as PDF
                return "exported"
            end if
            error number -1700
        end timeout
    end tell
end run
