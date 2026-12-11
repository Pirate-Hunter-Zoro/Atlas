package dynamicarray

import (
	"testing"
	"fmt"
)

func BenchmarkAppend(b *testing.B) {
	for _, s := range []int{1000,2000,4000,8000} {
		b.Run(fmt.Sprint(s), func(b *testing.B) {
			
		})
	}
}