// A small service that answers one question: is this clinic open?
package main

import (
	"encoding/json"
	"log"
	"net/http"
	"os"
	"time"
	_ "time/tzdata" // the image has no time zone files, so they are built in
)

var version = "dev"

type server struct {
	clinics map[string]Clinic
	now     func() time.Time
}

func (s server) routes() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /healthz", func(w http.ResponseWriter, _ *http.Request) {
		reply(w, http.StatusOK, map[string]any{"ok": true, "version": version})
	})
	mux.HandleFunc("GET /clinics/{id}", s.clinic)
	return mux
}

// clinic answers for now, or for the moment in ?at=2026-12-24T09:00:00Z.
func (s server) clinic(w http.ResponseWriter, r *http.Request) {
	c, ok := s.clinics[r.PathValue("id")]
	if !ok {
		reply(w, http.StatusNotFound, map[string]any{"error": errNoClinic.Error()})
		return
	}
	at := s.now()
	if q := r.URL.Query().Get("at"); q != "" {
		t, err := time.Parse(time.RFC3339, q)
		if err != nil {
			reply(w, http.StatusBadRequest, map[string]any{"error": "at must look like 2026-12-24T09:00:00Z"})
			return
		}
		at = t
	}
	out := map[string]any{"name": c.Name, "phone": c.Phone, "open": c.OpenAt(at), "today": "closed"}
	if span, ok := c.On(at.In(c.Zone)); ok {
		out["today"] = clock(span.Open) + " to " + clock(span.Close)
	}
	reply(w, http.StatusOK, out)
}

func reply(w http.ResponseWriter, code int, body any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(code)
	if err := json.NewEncoder(w).Encode(body); err != nil {
		log.Print("could not send the answer")
	}
}

func main() {
	addr := os.Getenv("ADDR")
	if addr == "" {
		addr = ":8000"
	}
	srv := &http.Server{
		Addr: addr, Handler: server{clinics(), time.Now}.routes(),
		ReadHeaderTimeout: 5 * time.Second, ReadTimeout: 10 * time.Second, WriteTimeout: 10 * time.Second,
	}
	log.Fatal(srv.ListenAndServe())
}
