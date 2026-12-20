"""Read image headings using the Windows OCR engine in a reusable worker."""

import base64
import json
import os
from pathlib import Path
import subprocess
from threading import Lock, Timer


_COMMAND = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$ocrType = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
$resultType = [Windows.Media.Ocr.OcrResult, Windows.Foundation, ContentType=WindowsRuntime]
$decoderType = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType=WindowsRuntime]
$imageType = [Windows.Graphics.Imaging.SoftwareBitmap, Windows.Foundation, ContentType=WindowsRuntime]
[Windows.Graphics.Imaging.BitmapPixelFormat, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapAlphaMode, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
$engine = $ocrType::TryCreateFromUserProfileLanguages()
if (!$engine) {
    foreach ($language in $ocrType::AvailableRecognizerLanguages) {
        $engine = $ocrType::TryCreateFromLanguage($language)
        if ($engine) { break }
    }
}
if (!$engine) { throw 'No Windows OCR language is installed.' }
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation'+[char]96+'1'
} | Select-Object -First 1
function Receive($operation, $type) {
    $task = $asTask.MakeGenericMethod($type).Invoke($null, @($operation))
    $task.GetAwaiter().GetResult()
}
$previousStashBounds = @()
function Read-PanelText($result, $width, $headingHeight, $region) {
    $stashBounds = [Collections.Generic.List[object]]::new()
    foreach ($line in $result.Lines) {
        $group = [Collections.Generic.List[string]]::new()
        $previous = $null
        foreach ($word in $line.Words) {
            $box = $word.BoundingRect
            $centerY = $box.Y + $box.Height / 2
            if (($centerY -ge $headingHeight) -ne ($region -eq 'footer')) { continue }
            if ($region -eq 'controller' -and
                    ($box.X -lt $width * .29 -or $box.Right -gt $width * .71 -or
                     $centerY -lt $headingHeight * .36 -or $centerY -gt $headingHeight * .68)) { continue }
            if ($region -eq 'heading' -and $word.Text -match '^(stash|truhe|lagertruhe|gildentruhe)$') {
                # Minimap labels can sit below the title bar. Labels in the world
                # can pass through the title bar while the player is moving.
                if ($box.Y -gt $headingHeight * 0.535) { continue }
                $stashBounds.Add($box)
                if ($script:previousStashBounds.Count) {
                    $stable = $false
                    foreach ($last in $script:previousStashBounds) {
                        $tolerance = 0.5 * [Math]::Max($box.Height, $last.Height)
                        $edgeDistance = [Math]::Min([Math]::Abs($box.X - $last.X), [Math]::Abs($box.Right - $last.Right))
                        if ($edgeDistance -le $tolerance -and [Math]::Abs($box.Y - $last.Y) -le $tolerance) {
                            $stable = $true
                            break
                        }
                    }
                    if (!$stable) { continue }
                }
            }
            if ($previous -and $box.X - $previous.Right -gt 1.5 * [Math]::Max($box.Height, $previous.Height)) {
                $group -join ' '
                $group.Clear()
            }
            $group.Add($word.Text)
            $previous = $box
        }
        if ($group.Count) { $group -join ' ' }
    }
    if ($region -eq 'heading') { $script:previousStashBounds = $stashBounds }
}
while ($line = [Console]::ReadLine()) {
    $stream = $null
    $randomAccess = $null
    $image = $null
    try {
        $headingHeight, $encoded = $line.Split(':', 2)
        $stream = [IO.MemoryStream]::new([Convert]::FromBase64String($encoded))
        $randomAccess = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($stream)
        $decoder = Receive ($decoderType::CreateAsync($randomAccess)) $decoderType
        $image = Receive ($decoder.GetSoftwareBitmapAsync(
            [Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8,
            [Windows.Graphics.Imaging.BitmapAlphaMode]::Ignore)) $imageType
        $result = Receive ($engine.RecognizeAsync($image)) $resultType
        if ([int]$headingHeight -lt 0) {
            # Every line with its box: text, left, top, width, height in image pixels.
            $rows = [Collections.Generic.List[object]]::new()
            foreach ($found in $result.Lines) {
                $left = $top = [double]::MaxValue
                $right = $bottom = 0
                foreach ($word in $found.Words) {
                    $box = $word.BoundingRect
                    $left = [Math]::Min($left, $box.X)
                    $top = [Math]::Min($top, $box.Y)
                    $right = [Math]::Max($right, $box.Right)
                    $bottom = [Math]::Max($bottom, $box.Bottom)
                }
                if ($right -gt $left) {
                    $rows.Add(@($found.Text, [int]$left, [int]$top, [int]($right - $left), [int]($bottom - $top)))
                }
            }
            $output = @{lines = $rows}
        } elseif ([int]$headingHeight -eq 0) {
            $centered = foreach ($title in $result.Lines) {
                $words = @(foreach ($word in $title.Words) { $word })
                if (!$words.Count) { continue }
                $first = $words[0].BoundingRect
                $last = $words[-1].BoundingRect
                $center = ($first.X + $last.Right) / 2
                if ($center -ge $image.PixelWidth * .38 -and $center -le $image.PixelWidth * .62 -and
                        $first.Y + $first.Height / 2 -le $image.PixelHeight * .8) { $title.Text }
            }
            $output = @{text = $centered -join [char]10}
        } else {
            $headings = (Read-PanelText $result $image.PixelWidth ([int]$headingHeight) 'heading') -join [char]10
            $footer = (Read-PanelText $result $image.PixelWidth ([int]$headingHeight) 'footer') -join [char]10
            $menu = (Read-PanelText $result $image.PixelWidth ([int]$headingHeight) 'controller') -join [char]10
            $output = @{text = $headings + [char]12 + $footer + [char]12 + $menu}
        }
    } catch {
        $output = @{error = $_.Exception.Message}
    } finally {
        if ($image) { $image.Dispose() }
        if ($randomAccess) { $randomAccess.Dispose() }
        if ($stream) { $stream.Dispose() }
    }
    [Console]::WriteLine((ConvertTo-Json -InputObject $output -Compress -Depth 4))
}
"""


# How long one request may take before the worker is stopped (seconds). The first of a new worker waits longer: it
# starts PowerShell and loads Windows' text recognition, a few seconds on a slow PC. With five seconds there it was
# stopped before its first answer, and so at every press of the Runeshape key (19.12.2026, users in the chat: "Alt+R
# does nothing").
TIMEOUT = 5
FIRST_TIMEOUT = 20


class WindowsPanelOCR:
    def __init__(self):
        self.process = None
        self.fresh = False  # the worker has not answered yet
        self.closed = False
        self.lock = Lock()
        # One request at a time: each answer is the line the worker writes after its request.
        self.exchange = Lock()

    def read(self, bitmap, heading_height):
        return self._request(bitmap, heading_height)["text"]

    def read_lines(self, bitmap):
        """Every line of text in the image with its box: ((text, left, top, width, height), ...) in pixels."""
        return tuple((str(text), int(left), int(top), int(width), int(height))
                     for text, left, top, width, height in self._request(bitmap, -1)["lines"] or ())

    def _request(self, bitmap, heading_height):
        with self.exchange:
            return self._exchange(bitmap, heading_height)

    def _exchange(self, bitmap, heading_height):
        with self.lock:
            if self.closed:
                return {"text": "", "lines": []}
            if self.process is None or self.process.poll() is not None:
                if self.process is not None:
                    self.process.stdin.close()
                    self.process.stdout.close()
                executable = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
                command = base64.b64encode(_COMMAND.encode("utf-16-le")).decode("ascii")
                self.process = subprocess.Popen(
                    [str(executable), "-NoProfile", "-NonInteractive", "-EncodedCommand", command],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    text=True, encoding="utf-8", creationflags=subprocess.CREATE_NO_WINDOW,
                )
                self.fresh = True
            process = self.process
        timeout = Timer(FIRST_TIMEOUT if self.fresh else TIMEOUT, process.kill)
        timeout.daemon = True
        timeout.start()
        try:
            encoded = base64.b64encode(bitmap).decode("ascii")
            process.stdin.write(f"{heading_height}:{encoded}\n")
            process.stdin.flush()
            line = process.stdout.readline()
        except (BrokenPipeError, ValueError) as error:
            raise OSError("Windows OCR worker stopped") from error
        finally:
            timeout.cancel()
        if not line:
            raise OSError("Windows OCR worker returned no result")
        self.fresh = False
        result = json.loads(line)
        if "error" in result:
            raise OSError(result["error"])
        return result

    def close(self):
        with self.lock:
            self.closed = True
            if self.process is not None and self.process.poll() is None:
                self.process.terminate()
