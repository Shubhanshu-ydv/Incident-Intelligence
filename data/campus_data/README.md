# Campus data and provenance

IncidentAtlas is an independent portfolio project. Chandigarh University's public materials provide location names and context for the Gharuan campus. All incidents, causes, timelines, service assignments, outcomes and procedures are fictional. They do not describe university infrastructure, actual incidents or official support practices.

## Building the CU-5.0 dataset

Run `python -m scripts.prepare_assets --data-only` from the repository root to reproduce the CSV and JSON exports. The generators keep the data separate from the evaluation questions.

| Source | Role |
| --- | --- |
| [Campus directory](../campus.py) and [scenarios](../university_scenarios.psv) | Service locations, categories, 30 open reports and 30 training procedures |
| [Seed generator](../../scripts/generate_campus.py) | Base tables and fixtures for the installation sequence |
| [History generator](../incident_history/) | Incident descriptions, shared events, context and timelines |
| [Outcome generator](../resolution_outcomes/) | Final history with verified fixes, unconfirmed closures and open work |
| [Casebook](../casebook/) | Diagnostic examples kept separate from incident counts |

The setup script stages each edition in order. The active edition contains **2,400 historical tickets** representing **2,070 distinct events**. Of the 2,400 tickets, 2,130 have a verified resolution, 150 closed without one and 120 remain active. The 30 additional open reports bring the workspace to 2,430 tickets. A ticket count can exceed the number of independent events supporting a diagnosis.

Use the complete location, department and room combination for a service point. Join a resolution to an incident using `incident_id`. Do not combine exports from multiple editions for analytics.

## Source interpretation

The [CU campus map](https://www.cuchd.in/maps/) establishes campus context. The [Student Welfare directory](https://www.cuchd.in/dsaa/students-welfare.php) distinguishes actual walk-in locations from catchment blocks. The latter are not treated as office locations. The directory provides the C3 Annexe wellbeing centre and student support points. [Student Care FAQs](https://www.cuchd.in/dsaa/attached_assets/student%20care%20faqs.pdf) support registration, accounts and uniform enquiries.

The [education loan brochure](https://www.cuchd.in/admissions/assets/brochures/education-loan-2025.pdf#page=13), [scholarship page](https://www.cuchd.in/scholarship/) and [exchange office](https://www.cuchd.in/international/inbound-exchange.php) document administrative locations. [CU computing activities](https://www.cuchd.in/uic/computing/activities.php) and a [conference schedule](https://www.cuchd.in/conference/srishti-irtthi/schedule.php) document E1 and D1 as venues. These are not evidence of exclusive departmental occupancy.

CU lists [3D printing](https://www.cuchd.in/research/additive-lab.php), [SEM](https://www.cuchd.in/technology-business-incubator/sem-lab.php) and [incubation](https://www.cuchd.in/technology-business-incubator/contact-us.php) in 3A. We preserve the university's 3A spelling. Room numbers are used only when published. Other rows identify a named facility or the documented area.

The directory is a subset. It does not claim to cover every block, classroom, hostel or academic programme.

## Additional facility sources

The [Central Library](https://www.cuchd.in/e-library/) and [library service descriptions](https://www.cuchd.in/student-services/libraries.php) provide context for circulation and journal access. The university's [boys' hostels](https://www.cuchd.in/dsaa/cu-hostel/boys-hostels.php) and [girls' hostels](https://www.cuchd.in/dsaa/cu-hostel/girls-hostels.php) list Nek Chand, Zakir, Sukhna and Tagore. Residence entries use facility names without room numbers. CU describes [CUIMS](https://www.cuchd.in/faq/) and [student support](https://www.cuchd.in/dsaa/students-welfare.php). The descriptions serve only as context for this exercise.
