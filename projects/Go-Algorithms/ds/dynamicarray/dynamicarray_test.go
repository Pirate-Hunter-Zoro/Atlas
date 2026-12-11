package dynamicarray

import (
	"fmt"
	"testing"
)

func BenchmarkAppend(b *testing.B) {
	sizes := []int{1000, 2000, 4000, 8000}
	for _, size := range sizes {
		b.Run(fmt.Sprint(size), func(b *testing.B) {
			for b.Loop() {
				// The body in here is timed
				arr := New[int]()
				for range size {
					arr.Append(0)
				}
			}
		})
	}
}

func TestAppend(t *testing.T) {
	cases := []struct{
		name string
		next int
	}{
		{"first", 0},
		{"second", 1},
		{"third", 2},
		{"fourth", 3},
		{"fifth", 4},
		{"sixth", 6},
		{"seventh", 9},
	}
	arr := New[int]()
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			arr.Append(c.next)
			if arr.At(arr.Len()-1) != c.next {
				t.Fatalf("Last value in array is %d, want %d", arr.At(arr.Len()-1), c.next)
			}
		})
	}
}