package main

import (
	"errors"
	"fmt"
	"time"
)

// Span is one opening time and one closing time, in minutes after midnight.
type Span struct{ Open, Close int }

// Clinic has a time zone and its hours for each weekday. A missing day means closed.
type Clinic struct {
	Name  string
	Zone  *time.Location
	Week  map[time.Weekday]Span
	Shut  map[string]bool // dates the clinic is closed, such as 2026-12-25
	Phone string
}

var errNoClinic = errors.New("no such clinic")

// On returns the hours for a date, and false if the clinic is closed that day.
func (c Clinic) On(day time.Time) (Span, bool) {
	if c.Shut[day.Format(time.DateOnly)] {
		return Span{}, false
	}
	s, ok := c.Week[day.Weekday()]
	return s, ok
}

// OpenAt says if the clinic is open at a moment. It opens on the minute and is closed at closing time.
func (c Clinic) OpenAt(t time.Time) bool {
	local := t.In(c.Zone)
	s, ok := c.On(local)
	now := local.Hour()*60 + local.Minute()
	return ok && now >= s.Open && now < s.Close
}

func clock(m int) string { return fmt.Sprintf("%02d:%02d", m/60, m%60) }

func clinics() map[string]Clinic {
	zone, err := time.LoadLocation("America/New_York")
	if err != nil {
		panic(err) // the time zone list is built into the program, so this is a bad build
	}
	week := map[time.Weekday]Span{}
	for d := time.Monday; d <= time.Friday; d++ {
		week[d] = Span{8 * 60, 17 * 60}
	}
	urgent := map[time.Weekday]Span{}
	for d := time.Sunday; d <= time.Saturday; d++ {
		urgent[d] = Span{7 * 60, 22 * 60}
	}
	shut := map[string]bool{"2026-12-25": true, "2027-01-01": true}
	return map[string]Clinic{
		"family": {Name: "Family Clinic", Zone: zone, Week: week, Shut: shut, Phone: "555-0110"},
		"urgent": {Name: "Urgent Care", Zone: zone, Week: urgent, Phone: "555-0111"},
	}
}
