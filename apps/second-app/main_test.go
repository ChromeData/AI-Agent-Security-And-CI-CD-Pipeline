package main

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"
)

func get(t *testing.T, path string) (int, map[string]any) {
	t.Helper()
	noon := func() time.Time { return time.Date(2026, 12, 23, 17, 0, 0, 0, time.UTC) } // noon in New York
	w := httptest.NewRecorder()
	server{clinics(), noon}.routes().ServeHTTP(w, httptest.NewRequest(http.MethodGet, path, nil))
	var body map[string]any
	if err := json.Unmarshal(w.Body.Bytes(), &body); err != nil {
		t.Fatalf("%s did not answer in JSON: %s", path, w.Body)
	}
	return w.Code, body
}

func TestOpen(t *testing.T) {
	for _, c := range []struct {
		why, path string
		open      bool
	}{
		{"now, a weekday at noon", "/clinics/family", true},
		{"first minute", "/clinics/family?at=2026-12-23T13:00:00Z", true},
		{"one minute early", "/clinics/family?at=2026-12-23T12:59:00Z", false},
		{"closing time counts as closed", "/clinics/family?at=2026-12-23T22:00:00Z", false},
		{"weekend", "/clinics/family?at=2026-12-26T17:00:00Z", false},
		{"holiday", "/clinics/family?at=2026-12-25T17:00:00Z", false},
		{"urgent care works the holiday", "/clinics/urgent?at=2026-12-25T17:00:00Z", true},
		{"summer time moves the opening", "/clinics/family?at=2026-07-01T12:00:00Z", true},
		{"already Friday in UTC, still Thursday night here", "/clinics/urgent?at=2026-12-18T02:30:00Z", true},
	} {
		if code, body := get(t, c.path); code != 200 || body["open"] != c.open {
			t.Errorf("%s: got %d %v, wanted open=%v", c.why, code, body, c.open)
		}
	}
}

func TestBadRequests(t *testing.T) {
	for path, want := range map[string]int{"/clinics/nowhere": 404, "/clinics/family?at=tomorrow": 400} {
		if code, body := get(t, path); code != want || body["error"] == nil {
			t.Errorf("%s: got %d %v, wanted %d and a reason", path, code, body, want)
		}
	}
}

func TestHoursText(t *testing.T) {
	if _, body := get(t, "/clinics/family"); body["today"] != "08:00 to 17:00" {
		t.Errorf("got %v", body["today"])
	}
	if _, body := get(t, "/clinics/family?at=2026-12-25T17:00:00Z"); body["today"] != "closed" {
		t.Errorf("holiday: got %v", body["today"])
	}
}
