// Produce a multiresolution ICO from the same geometry as web/mark.svg.
// Resource generation is a build step only, never a runtime dependency.
package main

import (
	"bytes"
	"encoding/binary"
	"image"
	"image/color"
	"image/png"
	"math"
	"os"
)

func main() {
	sizes := []int{16, 24, 32, 48, 64, 128, 256}
	head, body := new(bytes.Buffer), new(bytes.Buffer)
	binary.Write(head, binary.LittleEndian, [3]uint16{0, 1, uint16(len(sizes))})
	for _, side := range sizes {
		im := image.NewNRGBA(image.Rect(0, 0, side, side))
		for j := 0; j < side; j++ {
			for i := 0; i < side; i++ {
				var r, g, b, n int
				for sub := 0; sub < 16; sub++ {
					x := ((float64(i) + (float64(sub%4)+.5)/4) * 36 / float64(side)) - 18
					y := ((float64(j) + (float64(sub/4)+.5)/4) * 36 / float64(side)) - 18
					if math.Hypot(max(0, math.Abs(x)-8), max(0, math.Abs(y)-8)) > 10 {
						continue
					}
					u, v := x*.866+y*.5, y*.866-x*.5
					a, z, c := 16, 59, 55
					if math.Abs(math.Hypot(u, v)-11.5) < .95 || math.Abs(math.Hypot(u*2.12, v)-11.5) < 1.3 || (math.Abs(v) < .95 && math.Abs(u) < 11.5) {
						a, z, c = 148, 244, 205
					}
					if math.Hypot(x-10, y+6) < 3 {
						a, z, c = 255, 255, 255
					}
					r += a
					g += z
					b += c
					n++
				}
				if n != 0 {
					im.SetNRGBA(i, j, color.NRGBA{uint8(r / n), uint8(g / n), uint8(b / n), uint8(n * 255 / 16)})
				}
			}
		}
		start := body.Len()
		if err := png.Encode(body, im); err != nil {
			panic(err)
		}
		head.Write([]byte{byte(side), byte(side), 0, 0, 1, 0, 32, 0})
		binary.Write(head, binary.LittleEndian, [2]uint32{uint32(body.Len() - start), uint32(6 + 16*len(sizes) + start)})
	}
	if err := os.WriteFile("client.ico", append(head.Bytes(), body.Bytes()...), 0600); err != nil {
		panic(err)
	}
}
