---
name: architect
description: Author or review the design against Software Architecture Decision Rubric
disable-model-invocation: true
---

# Software Architecture Decision Rubric

> Distilled from Milan Jovanovic's 66 blog posts about Clean Architecture, DDD, Modular Monolith, Vertical Slice Architecture. Last updated: **2026-12-01**

---

## 1. Macro-Architecture Selection Rubric

### 1.1 System Topology Decision Matrix

| Architecture Style | Use When (Triggers) | Skip When (Disqualifiers) | Primary Risk |
| :--- | :--- | :--- | :--- |
| **Single Project (Feature Folders)** | Simple CRUD, prototypes/MVPs, small focused microservices, internal admin/migration tools, 5–10 total files. | Complex multi-entity invariants; multi-team codebase; multi-year lifespan with evolving rules. | Uncontrolled coupling if complexity grows without refactoring. |
| **Simple 3-Layer** | Moderate complexity; team already productive in layers; full Clean Architecture rigor unjustified. | High domain complexity requiring pure domain isolation; rapid parallel feature delivery across growing teams. | Data/ORM concerns leaking into business services. |
| **Vertical Slice Architecture (VSA)** | Independent features; CRUD-heavy or widely varying feature complexity; fast iteration; parallel team work (low merge conflicts); CQRS already adopted. | Heavy shared business logic across many features (e.g., 10+ slices sharing pricing rules); strict compile-time project boundary enforcement required. | Duplication of business rules across slices; slice-to-slice coupling. |
| **Clean Architecture (CA)** | Complex business rules/invariants; 2+ year lifespan; multiple teams; high testability/regulatory requirements (finance, healthcare); uniformity valued. | Simple CRUD APIs; prototypes/MVPs (<6-month lifespan); narrow single-purpose microservices; internal one-off tools. | Over-engineering simple features; "mapping mania"; unnecessary indirection. |
| **Pragmatic Hybrid (CA + VSA)** | Complex shared domain model **and** many independent use cases. Project-level layer boundaries (`Domain`, `Application`, `Infrastructure`, `Api`) + feature-folder slices inside `Application`/`Api`. | Trivial CRUD (use Single Project/VSA) or completely independent bounded contexts needing data isolation (use Modular Monolith). | Forcing trivial read slices through heavy repository/domain layers. |
| **Modular Monolith** | Multiple distinct business capabilities (4–10 modules); team size ~2–15 developers; uncertain initial boundaries; strong consistency needed; limited DevOps maturity; latency-sensitive inter-module calls. | Single bounded context CRUD app; >50 devs needing independent deployment pipelines; extreme asymmetric scaling (e.g., 100x load on one module); polyglot runtime requirement. | Degrading into a Big Ball of Mud if data/code boundaries are not enforced. |
| **Microservices** | Proven concrete drivers: independent scaling (asymmetric load), independent deployment cadence, polyglot tech stack (e.g., Python ML + .NET), hard process fault isolation, 50+ devs in autonomous teams. | "To learn microservices"; shifting/unproven boundaries; strong cross-module data joins; team <15 devs; insufficient CI/CD, container orchestration, or distributed observability maturity. | Distributed monolith (shared DB, coupled deploys, network failure modes + operational tax). |

### 1.2 Clean vs. Onion vs. Hexagonal Architecture
All three enforce the **Dependency Rule** (business logic at the center, infrastructure at the edges, compile-time dependencies point inward) and yield nearly identical `.NET` project topologies (`Domain`, `Application`, `Infrastructure`, `Presentation`).

| Dimension | Hexagonal (Ports & Adapters) | Onion Architecture | Clean Architecture |
| :--- | :--- | :--- | :--- |
| **Core Model** | Application hexagon + Driving (primary) & Driven (secondary) ports/adapters. | Concentric rings: Domain Model → Domain Services → Application Services → Infrastructure. | Entities → Use Cases → Interface Adapters → Frameworks & Drivers. |
| **Prescriptiveness** | Low (mental model; flexible structure). | Medium (explicit domain service ring). | High (prescriptive use cases + input/output boundaries). |
| **Pick When** | Polyglot teams; multi-channel adapter swappability focus. | Layer discipline desired without CA prescriptiveness. | .NET ecosystems needing standardized templates, guides, and explicit use-case focus. |

**Rule:** Treat as compatible terminology, not binary choices. Never argue over "port" vs. "interface"; enforce dependency direction instead.

### 1.3 Microservice Extraction Gate (From Modular Monolith)
**Gate 1: Concrete Driver Required (At least 1 must be true):**
1. **Asymmetric Scaling:** One module requires ~10x–100x compute of others (verify horizontal monolith scaling is no longer cheaper first).
2. **Deployment Cadence Mismatch:** One team needs multiple deploys/day while the monolith deploys weekly.
3. **Technology Diversity:** Module requires a non-.NET runtime/stack.
4. **Hard Fault Isolation:** Out-of-memory/crash in one module (e.g., notifications) must never crash core paths (e.g., ordering).

**Gate 2: Readiness Checklist (All 3 mandatory before extraction; otherwise fix monolith first):**
1. **Clean Public API:** Consumers depend only on `I{Module}Module` contracts; zero direct internal references.
2. **Enforced Data Isolation:** Dedicated schema/database; **zero** cross-module foreign keys (verify via `pg_constraint` / system catalog query) and zero cross-schema SQL joins.
3. **Event-Driven Communication:** Asynchronous integration events via `IIntegrationEvent` (not chatty synchronous calls).

**Extraction Execution Protocol:**
1. Remove any cross-module FKs; convert to eventual consistency via integration events.
2. Swap in-process `I{Module}Module` DI implementation for an HTTP/gRPC client adapter (consumer code and interface remain unchanged); add retries, timeouts, and circuit breaker.
3. Swap in-process `IEventBus` for a message broker (RabbitMQ/Azure Service Bus via MassTransit) + **Outbox Pattern**.
4. Extract to independent repo/folder, CI/CD pipeline, container host, and database instance using **Strangler Fig** routing to preserve rollback.

### 1.4 Incremental Migration Paths
* **Simple → Clean Architecture:** Single project with feature folders → extract `Domain` project when invariants emerge → extract `Application` & `Infrastructure` → add CI architecture tests.
* **Layered → Vertical Slices:** Add `Features/` alongside `Controllers/`/`Services/` → build all new features as slices → opportunistically collapse touched legacy features into slices → leave untouched legacy code alone → delete layers as they empty.
* **Legacy Monolith → Modular Monolith (Strangler Fig):**
  1. **Routing Seam:** Put legacy + new module behind shared interface switched by `IFeatureManager` feature flag (or YARP reverse proxy if separate apps) for zero-redeploy cutover/rollback.
  2. **Pick First Candidate:** Least coupled, highest value (Notifications, Payments, User Profiles). Migrate **one module at a time** (~6–11 weeks/module; pipeline scoping of module $N+1$ during parallel run of $N$).
  3. **Data Sync:** Coexist new module schema in shared DB; sync via polling `BackgroundService` (capture `syncStartedAt` *before* query; create DI scope per tick) or in-process event hooks.
  4. **Parallel Run (Read Paths Only):** Run legacy + new simultaneously, log value mismatches (`record.Equals`), return legacy result until verified. Never double-execute writes.
  5. **Cutover & Cleanup:** Flip flag → retain rollback window → stop sync → delete legacy code → drop legacy tables.

---

## 2. Strategic Domain Design & Module Boundaries

### 2.1 DDD Adoption & Subdomain Investment Gate
Adopt DDD **only if** all three hold: (1) business logic complexity has real failure consequences, (2) domain experts exist to explain rules, (3) domain will evolve over time.

| Subdomain Type | Definition | Investment & Modeling Strategy |
| :--- | :--- | :--- |
| **Core** | Competitive differentiator (e.g., pricing engine, order-matching algorithm). | Highest investment; full Tactical DDD (Rich Domain Model, Aggregates, Value Objects, Domain Events). |
| **Supporting** | Necessary for business, non-differentiating (e.g., standard inventory tracking). | Moderate investment; simpler models (upgrade to rich model only where specific rule complexity justifies it). |
| **Generic** | Commodity capability with established solutions (e.g., email, or auth unless auth *is* the product). | Minimal investment; off-the-shelf/SaaS or simple CRUD. |

**Rule:** Always begin with **Strategic DDD** (subdomains, bounded contexts, context maps, ubiquitous language) before **Tactical DDD**. Revisit boundaries whenever code or integration reveals language/ownership friction.

### 2.2 EventStorming Discovery Protocol
Use for greenfield unfamiliar domains, monolith decomposition, legacy onboarding, or inter-department vocabulary clashes. Skip for well-understood CRUD.
* **Attendees:** 6–12 people combining developers (questions) and domain experts/ops (answers). **Hard Blocker:** Reschedule if no domain experts attend.
* **Color Legend (Standard):**
  * **Orange:** Domain Event (past tense, business fact).
  * **Blue:** Command (intent preceding event).
  * **Small Yellow:** Actor (role issuing command).
  * **Pink:** External System.
  * **Purple/Lilac:** Policy (reactive rule: "whenever X, do Y").
  * **Green:** Read Model (data actor needs to decide).
  * **Large Yellow:** Aggregate (accepts command, emits event; added *last*).
  * **Red:** Hotspot (disagreement/question; flag and defer).
* **Execution Phases:**
  1. *Chaotic Exploration (60–90m):* Parallel orange stickies in rough time order; allow duplicates.
  2. *Enforce Timeline (60m):* Left-to-right walkthrough; merge duplicates, enforce past tense, flag disagreements with red stickies.
  3. *Pivotal Events (30m):* Mark vocabulary/actor handoffs with vertical tape. **Rule:** Pivotal events *suggest* boundaries; validate against language, invariants, data ownership, and teams.
  4. *Process/Design Layering:* Add commands, policies, read models, and aggregates (`Actor → Command → Aggregate → Event → Policy → Next Command`).
* **Failure Modes:** Senior architect narrating; resolving red hotspots live; modeling ideal "to-be" instead of "as-is" (including workarounds); treating every sticky as code; failing to assign hotspot follow-up owners.

### 2.3 Ubiquitous Language Rules
* **Zero Translation:** Use identical business terms in speech, docs, namespaces, commands, methods, events, statuses, error codes, and xUnit test names (`PlaceOrder`, `Order.Cancel()`, `OrderPlaced`, `Order.CannotCancelShipped`).
* **Ban Technical CRUD Verbs in Domain:** Replace `InsertOrder`, `UpdateOrderStatus`, `OrderEntity`, `OrderDTO`, `ProcessPayment`, `FlagAsInactive` with `PlaceOrder`, `Cancel`/`Ship`, `Order`, `OrderSummary`, `ChargePayment`, `DeactivateAccount`.
* **Force Precision:** Challenge vague business terms ("order is done") to uncover distinct lifecycle states before coding. Maintain a repo-resident Markdown glossary updated in the same PR as renames.
* **Context Scope:** Each Bounded Context owns its own Ubiquitous Language. Identical words (`Product`, `Customer`, `Order`) intentionally map to different classes across contexts. If one module accumulates synonyms ("client", "customer", "account"), split the bounded context.

### 2.4 Bounded Context & Module Boundary Rubric
* **Boundary Signals:** Different meanings for the same word; different attributes needed for the same concept; different validation rules; independent team ownership.
* **3-Step Drawing Process:**
  1. List business capabilities (not entities or technical layers).
  2. Group capabilities that change together by cohesion.
  3. **The Change Test:** Ask *"If business rule X changes, how many modules change?"* Target = **1 module**.
* **Sizing & Coupling Heuristics:**
  * Target **4–10 modules** for a typical Modular Monolith.
  * **Too Fine:** Entity-based modules (`OrderModule`, `CustomerModule`, `ProductModule`) causing chatty calls (1 operation touching 5 modules) → merge chatty modules (e.g., fold Pricing into Ordering).
  * **Too Coarse:** >15–20 entities in one module → split along emerging sub-languages.
  * **Forbidden:** Technical modules (`ApiModule`, `DatabaseModule`, `BusinessLogicModule`).
* **Data Ownership:** Separate schemas (`ordering.orders`, `catalog.products`) or separate databases; zero direct cross-module table access or joins. Share data via synchronous contracts (when live data is required and availability coupling is acceptable) or local read copies synced via integration events.
* **Communication:** Cross-module dependencies must target `*.Contracts` assemblies only (public interfaces, integration event records, simple DTOs).

### 2.5 Context Mapping & Anti-Corruption Layer (ACL) Rubric
**Upstream vs. Downstream** measures **influence** (whose model, schema, and release schedule prevail), *not* data-flow direction.

| Relationship Pattern | Dynamics & Cost | Use When | Failure Mode / Guardrail |
| :--- | :--- | :--- | :--- |
| **Partnership** | Symmetric; teams plan interfaces and changes together. | Tightly coupled product contexts (e.g., Ordering + Fulfillment) with aligned roadmaps. | Fails when one team's priorities consistently override the other's → renegotiate to Customer-Supplier or Conformist. |
| **Shared Kernel** | Small, co-owned subset of domain types/schema; both teams approve every change. | Closely collaborating teams in one codebase/monolith. | Couples release schedules; becomes a dumping ground → shrink or split if it changes weekly. |
| **Customer-Supplier** | Downstream needs enter upstream backlog; versioned contracts, deprecation windows, consumer-driven contract tests. | Internal upstream/downstream teams where downstream has organizational leverage. | Requires explicit prioritization agreement, not just contract tests. |
| **Conformist** | Downstream adopts upstream model/names verbatim (zero translation). | Peripheral/generic integrations where upstream model already fits local needs. | Upstream renames ripple through entities/DB/rules. **Audit test:** *"If upstream changes shape next quarter, how many files change?"* If "most of the module," promote to ACL. |
| **Anti-Corruption Layer (ACL)** | Downstream builds translation boundary converting external schemas, types, and semantics into local Ubiquitous Language. | Integrating legacy systems (e.g., cryptic ERP codes), third-party APIs, or mismatched internal modules into a Core domain. | Maintenance cost of adapters/contract tests; cannot hide fundamental business-meaning changes. Skip if external contract already matches local model. |
| **Open Host Service + Published Language** | Upstream offers one standardized public API/event schema (OpenAPI/versioned contracts) to all consumers equally. | Serving many downstream consumers (e.g., platform APIs, Modular Monolith public module APIs). | Requires product-level versioning and deprecation discipline. |
| **Separate Ways** | Zero integration; duplicate trivial features/lookup tables (e.g., country codes). | Integration/coordination cost exceeds duplication cost. | Unnecessary integration for trivial shared data. |

**ACL Implementation Rules (Clean Architecture):**
* Define the local contract/interface + local DTOs in `Application` (`IOrderImportService`, `ImportedOrder`). Local DTOs are *not* reconstituted aggregates and must not bypass domain creation rules.
* Keep external DTOs (`[JsonRequired]` to distinguish missing fields from zero), HTTP clients, and translators in `Infrastructure`.
* **Translate semantics, not just names:** Verify documented meanings (e.g., currency assumptions, status codes). Throw/fail explicitly on unknown upstream codes rather than silently defaulting to a valid state. Distinguish transport failures/malformed responses from `404 NotFound`.
* **Webhooks/Pushed Events:** Authenticate and validate before translating into a local command/message. Never blindly broadcast raw provider webhooks as domain events. Preserve external event ID as an idempotency key and persist processed-ID + local state + outbox atomically. Keep business decisions in the local aggregate, not in the translator.

### 2.6 Shared Kernel Governance Rubric
* **Include ONLY Types Needed by ≥2 Modules:**
  * Base domain primitives (`Entity`, `AggregateRoot`, `ValueObject`).
  * Cross-cutting interfaces (`IDomainEvent`, `IIntegrationEvent`, `IIntegrationEventHandler<T>`, `IUnitOfWork`).
  * Functional error types (`Result`, `Result<T>`, `Error`).
  * Shared strongly typed IDs crossing module boundaries (`CustomerId`, `ProductId`).
  * Optionally integration event records (alternative: keep only `IIntegrationEvent` in `SharedKernel` and place event records in each owning module's `*.Contracts` project; pick one convention consistently).
* **Exclude Strictly:** Module-specific entities/logic (`Order`), infrastructure code (EF Core, HTTP, logging), single-module utilities (`StringExtensions`), API DTOs/ViewModels. **Litmus test:** *If removing a type breaks only one module, remove it.*
* **Zero External NuGet Dependencies:** `SharedKernel.csproj` references only the .NET BCL. Implementations and DI registration extensions (e.g., `AddSharedKernel()`, `DomainEventDispatcher`) belong in `Common.Infrastructure` / shared infrastructure.
* **Governance:** Mandatory code review by representatives of all consuming modules; additive backward-compatible evolution (avoid breaking renames/removals); minimal surface area ("when in doubt, don't share").

---

## 3. Solution Topology, Dependency Rule & Layer Responsibilities

### 3.1 The Dependency Rule & Project Reference Graph
**Core Constraint:** Source code dependencies point strictly **inward**. Nothing in an inner ring may reference an outer ring.

```text
Api (Composition Root / Presentation) ──► Application, Infrastructure, Persistence
Infrastructure / Persistence          ──► Application (transitively Domain)
Application                           ──► Domain
Domain                                ──► (Nothing; .NET BCL only)
```

* **Flow of Control vs. Source Dependency:** At runtime, control flows *outward* (`Handler` → `IOrderRepository` → `OrderRepository`/EF Core). At compile time, both `Handler` and `OrderRepository` depend *inward* on the `Application`/`Domain`-owned interface via Dependency Inversion, wired at the **Composition Root** (`Api/Program.cs`).
* **NuGet Package Rule:**
  * `Domain`: **Zero** NuGet packages. (Keep `IDomainEvent` as a plain marker interface; avoid `MediatR.Contracts` coupling unless deliberately accepted, especially given MediatR's commercial licensing.)
  * `Application`: Abstractions and infrastructure-free libraries only (`FluentValidation`, MediatR contracts, pragmatically `Microsoft.Extensions.Logging.Abstractions`). **Forbidden:** EF Core, Dapper, MassTransit, HTTP clients, cloud SDKs, ASP.NET Core.
  * `Infrastructure` / `Persistence`: All heavy framework packages (EF Core, Npgsql, Redis, RabbitMQ, SMTP, JWT, external SDKs). Split `Infrastructure` into `Persistence`, `Caching`, `Messaging`, `Email` projects when a single project accumulates excessive packages.
* **No Service Locator:** Never resolve services from DI inside Domain entities; pass required collaborators/values as method parameters.

### 3.2 Layer Responsibility Matrix

| Concern | Domain | Application | Infrastructure / Persistence | Presentation (`Api`) |
| :--- | :--- | :--- | :--- | :--- |
| **Core Contents** | Entities, Aggregate Roots, Value Objects, Smart Enums, Domain Events, Domain Services, Domain Exceptions/Errors, (optionally) Repo Interfaces. | Use Cases (Commands/Queries/Handlers), Validators, Pipeline Behaviors/Decorators, DTOs, Port Interfaces (`IUnitOfWork`, `IEmailService`, `ICurrentUserService`, `ICacheService`, Repo Interfaces). | `DbContext`, `IEntityTypeConfiguration<T>`, Repositories, Interceptors, External API Clients, ACL Adapters, Email, Caching, Brokers, AuthN/JWT, `CurrentUserService`, Background Jobs. | Minimal APIs / Controllers, Request/Response Models, Endpoint Filters, Global `IExceptionHandler`, Problem Details mapping, OpenAPI, Composition Root (`Program.cs`). |
| **Error Handling** | Throw `DomainException` for invariant violations / impossible states (or return `Result` for expected domain rule failures). | Return typed `Result<T>` with `ErrorType` for expected business failures (`NotFound`, `Validation`, `Conflict`, `Forbidden`). Never `try/catch` for control flow. | Let unexpected infrastructure exceptions propagate untouched. | Map `Result` failures and unhandled exceptions uniformly to RFC 9457 Problem Details. |
| **Logging** | **None.** Raise domain events instead. | Automatic entry/exit/timing/failure via `LoggingBehavior`. | Direct `ILogger` around external calls (before/after; never log-and-rethrow). | Request/response middleware (`UseSerilogRequestLogging`) + single exception log in Global Exception Handler. |
| **AuthN / AuthZ** | Resource ownership/membership rules (`project.IsOwner(userId)`). | `ICurrentUserService` interface; fine-grained role/permission checks via pipeline behavior or handler. | JWT/cookie/OAuth setup; `CurrentUserService` (`IHttpContextAccessor`); `IClaimsTransformation`. | Coarse `[Authorize]` / `RequireAuthorization()` gates; `401`/`403` HTTP responses. |
| **Transactions** | Defines aggregate consistency boundaries; never touches persistence. | Owns transaction boundary (use case decides atomicity) via `IUnitOfWork` or `ITransactionManager`. | Implements `IUnitOfWork` (`DbContext`), `BeginTransactionAsync`, and EF Core execution strategies. | Never starts transactions (no transaction-per-HTTP-request middleware). |
| **Caching** | **Ignorant.** No cache references; no invariant may depend on cached state. | Owns `ICacheService` interface, caching policy (`ICachedQuery`), and eviction event handlers. | Implements `ICacheService` (Redis, `HybridCache`, `IMemoryCache`), serialization, repository decorators. | HTTP response caching headers only (if applicable). |
| **Background Jobs** | Enforces domain rules invoked by use cases. | Owns the command/use case executed by the job (zero scheduler awareness). | Thin scheduling shell (`BackgroundService`, Quartz `IJob`, Hangfire) + infra-only jobs (Outbox processor). | Alternative host for entry-point jobs; wires `AddHostedService` / `AddQuartz`. |

### 3.3 Solution & Folder Organization Rubric

#### Clean Architecture 5-Project Template (`.NET 9/10`)
```text
src/
  MyApp.Domain/          # Zero NuGet pkgs; group by aggregate (Orders/, Customers/, Shared/), NOT Entities/ValueObjects/
  MyApp.Application/     # CQRS interfaces, Validators, Behaviors, Abstractions/, feature folders
  MyApp.Persistence/     # EF Core DbContext, Configurations/, Repositories/ (merge into Infrastructure for smaller apps)
  MyApp.Infrastructure/  # Auth, Email, Caching, Time, External APIs
  MyApp.Api/             # Minimal APIs/Endpoints, GlobalExceptionHandler, Program.cs composition root
tests/
  MyApp.Domain.UnitTests/
  MyApp.Application.UnitTests/
  MyApp.Infrastructure.IntegrationTests/
  MyApp.Api.FunctionalTests/
  MyApp.ArchitectureTests/
```
* **DI Modularity:** Each outer layer exposes exactly one extension method (`AddApplication()`, `AddPersistence(config)`, `AddInfrastructure(config)`) so `Program.cs` stays declarative.
* **Repository Interface Placement:** Defensible in `Domain` (classic DDD: aggregate contract) or `Application` (100% persistence-free domain; repos as ports, except when a Domain Service requires one). Pick **one** convention and enforce via architecture tests.
* **Custom `dotnet new` Template:** Prefer extracting a template from a shipped production skeleton over trimming public templates (which bundle unwanted Identity/mapping/UI defaults). Add `.template.config/template.json` with `"sourceName": "MyApp"` and install via `dotnet new install ./path`.

#### Use Case Organization (Application Layer)
| Strategy | Layout | Verdict |
| :--- | :--- | :--- |
| **1. By Feature / Aggregate** *(Screaming Architecture)* | `Orders/PlaceOrder/{Command,Handler,Validator}.cs` | **Recommended.** Co-locates files that change together; minimal merge conflicts; navigable at 200+ use cases. |
| **2. By CQRS Split** | `Commands/Orders/PlaceOrder/...`, `Queries/Orders/...` | **Situational.** Use only if read/write sides have separate teams or deployments. Otherwise splits features across two trees (`Command`/`Query` suffix already signals side). |
| **3. By Technical Type** | `Commands/`, `Handlers/`, `Validators/`, `Dtos/` | **Avoid.** Breaks past ~100 use cases; adding 1 feature touches 4 distant folders. |

* **Naming:** Verb-noun Ubiquitous Language (`PlaceOrderCommand`, `CancelOrderCommand`, `GetOrderByIdQuery`, `RegisterCustomerCommand`). Never share one command between Create and Update (distinct validation/rules).
* **Handler Size:** Target ≤30–40 lines ("table of contents": load → call domain → save). If larger, push rules to Domain Entity or Domain Service.
* **Shared DTOs:** Place in feature root (`Orders/OrderResponse.cs`) or `Orders/Shared/`. Prefer two small query-specific DTOs over one bloated shared DTO.
* **File Granularity:** Separate files per use case folder (default in CA) vs. single-file static wrapper (`public static class PlaceOrder { Command, Validator, Handler }`, preferred in VSA/small apps). Split single-file slice into a folder at **~150–200 lines**.

#### Vertical Slice Architecture Scaling Layout
* **5–50 Features (Single Project Default):**
  * `Features/{Area}/{VerbNoun}.cs` + `{Area}Module.cs` (endpoints).
  * `Domain/` (shared entities/VOs/primitives).
  * `Data/` (`ApplicationDbContext`, `Configurations/`, `Migrations/`).
  * `Shared/` (pipeline behaviors, middleware, `ICommand`/`IQuery`, `ResultExtensions`; keep boring and never add business logic).
  * `tests/.../Features/{Area}/` mirroring source tree 1:1.
* **50+ Features:** Group `Features/` by domain area/bounded context (`Ordering/`, `Catalog/`, `Identity/`, `Shipping/`). Split into separate `.csproj` assemblies only when compile-time boundary enforcement or multi-team contention requires evolving into a Modular Monolith.
* **VSA Hygiene Conventions:** Namespace mirrors folder (`IDE0130`); handlers are `internal`; one route prefix per module; **zero** slice-to-slice `using` references (share via Domain or events).

#### Modular Monolith Solution Structure
```text
src/
  Api/                                  # Single host referencing all Modules.*.Infrastructure
  Common/
    Common.Application/                 # IEventBus, IIntegrationEvent, Result, base abstractions
    Common.Infrastructure/              # InProcessEventBus, shared infra wiring
  Modules/{ModuleName}/
    {Module}.Domain/                    # Pure domain
    {Module}.Application/               # References own Domain + Common.Application + other Modules' *.Contracts ONLY
    {Module}.Infrastructure/            # Own DbContext, Migrations, Endpoints (<FrameworkReference Include="Microsoft.AspNetCore.App" />)
    {Module}.Contracts/                 # Public I{Module}Module, integration events, simple DTOs (ONLY cross-module ref allowed)
```
* **Registration Gotcha:** Each module's `Add{Module}Module()` sits in `Infrastructure` but must scan `{Module}.Application` assembly for MediatR handlers/validators (`typeof(GetProductsQuery).Assembly`), or requests fail at runtime.

---

### 3.4 Layer Mapping & CQRS Data Access Rubric

#### When to Map
* **Map when:** External API contract differs from internal shape; hiding sensitive/internal fields; preventing domain entity serialization; returning computed/aggregated views.
* **Skip mapping when:** Request and Command are field-for-field identical (reuse type; avoid "Mapping Mania" where 1 request traverses 6 DTOs).

#### Mapping Approaches (Ranked)
| Rank | Approach | Use For | Pros / Cons |
| :--- | :--- | :--- | :--- |
| **1** | **EF Core `Select` Projections** | **All Read Queries (CQRS)** | Zero entity loading, zero mapping code, minimal SQL columns fetched. |
| **2** | **Manual Extension Methods** (`ToCommand()`, `ToResponse()`) | **Commands & Entity→DTO** | Explicit, compile-time safe, trivial to debug, zero dependencies. |
| **3** | **DTO Constructor Mapping** (`new OrderResponse(order)`) | Application-layer DTOs | Self-contained, but couples DTO to Domain (avoid if DTO lives in Presentation). |
| **4** | **Mapster** | Large flat models needing codegen | Faster than AutoMapper + source gen (`[AdaptFrom]`), but adds dependency and still requires explicit config for Value Objects / smart enums. |
| **5** | **AutoMapper** | **Avoid** | Implicit convention magic, runtime failures, poor debuggability, overhead, now **commercial**. |

#### CQRS Read-Side Access Options (Clean Architecture)
Commands always load full aggregates via repositories → execute domain rules → commit via `IUnitOfWork`. Queries bypass the Domain layer:
1. **Query-Specific Read Interface (`IOrderReadService`)** implemented in Infrastructure: Purest dependency hygiene; higher interface boilerplate.
2. **`IApplicationDbContext` (`DbSet<T>`)** in Application: Pragmatic default for most teams; exposes EF Core types in Application, so restrict strictly to read queries.
3. **Dapper + `IDbConnectionFactory` (or `IDbConnection`)**: Optimal for complex multi-result queries (`QueryMultipleAsync`), high throughput, and raw SQL in VSA/CQRS; adds a second data-access paradigm to maintain.

* **Separate Read Store Scaling:** Start with **1 database**. Introduce a read replica or denormalized read table only under measured read pressure. Only query slices change. Account for **eventual consistency** (return created ID/resource from the command rather than immediately re-querying).

---

### 3.5 Presentation Layer Rubric (Minimal APIs, REPR & Carter)

* **Thin Adapter Rule:** Endpoints do exactly two things: (1) map HTTP input → Command/Query; (2) map `Result` → HTTP response / RFC 9457 Problem Details (`ToProblemDetails()`). Zero business logic, zero direct `DbContext` calls in CA.
* **Minimal APIs vs. MVC Controllers:**
  * Prefer **Minimal APIs** for new projects: lower ceremony, slightly faster (bypasses MVC pipeline), native `.NET 9+` `AddOpenApi()`/`MapOpenApi()` (no Swashbuckle required), natural fit for REPR.
  * Keep **Controllers** only when heavily reliant on MVC-specific features (complex filter ordering, view results, legacy model-binding conventions).
* **REPR Pattern (Request–Endpoint–Response):** One focused class/file per HTTP operation (20–50 lines), injecting only that operation's dependencies into the static `Handle` method. Eliminates 500-line God controllers, constructor bloat, and merge conflicts.
* **Endpoint Organization & Registration Options:**
  1. **Plain Minimal APIs + `IEndpoint` Auto-Discovery (Default):** Define `public interface IEndpoint { void MapEndpoint(IEndpointRouteBuilder app); }` and scan assembly (~30 lines reflection, `Activator.CreateInstance` since endpoints are stateless). Zero third-party dependencies.
  2. **Static Extension Classes (`OrderEndpoints.MapOrderEndpoints`)**: Explicit grouping with `app.MapGroup("/api/orders").WithTags("Orders")`; manual calls in `Program.cs`.
  3. **Carter (`ICarterModule`)**: Ready-made convention (`builder.Services.AddCarter(); app.MapCarter();`); thin wrapper over Minimal APIs; great for VSA feature folders (`OrdersModule.cs`).
  4. **FastEndpoints**: Full REPR framework with built-in pipeline/validation; use only if accepting a framework abstraction over ASP.NET Core.
* **Endpoint Filters (`IEndpointFilter`):** Minimal API equivalent of action filters. Use for HTTP-only cross-cutting concerns. **Rule:** Validate in **either** an Endpoint Filter **or** a Pipeline Behavior, never both.

---

## 4. Tactical Domain-Driven Design Rubric

### 4.1 Domain Logic Pattern Selection
| Pattern | Mechanics | Use When | Avoid When |
| :--- | :--- | :--- | :--- |
| **Transaction Script** | Procedural method per use case (load → validate → calculate → save); data-only records. | Simple CRUD, independent short operations, reporting endpoints, settings screens. | Rules/invariants are shared across multiple operations or lifecycles evolve together. |
| **Anemic Domain Model** | Public getter/setter entities + all rules in services. | Acceptable only for trivial CRUD / data-centric tools. | **Anti-pattern** when paying for DDD/CA layers while entities cannot protect their own state. |
| **Rich Domain Model** | Data + behavior encapsulated on entities/VOs; private constructors/setters; guarded methods; domain events. | Complex invariants, multi-state lifecycles, rules invoked by multiple callers/services. | Rule-free CRUD screens (unnecessary ceremony). |

* **Mixed-Pattern Rule:** Patterns can coexist in one application (e.g., Rich Domain Model for Ordering, Transaction Script for Admin Settings).
* **5-Step Anemic → Rich Refactoring:** (1) Make setters `private` (use compiler errors to locate mutations) → (2) Move service logic into entity domain methods → (3) Encapsulate collections (`AsReadOnly()`) → (4) Replace primitives with Value Objects → (5) Add private constructors + static factory methods.

### 4.2 The Always-Valid Domain Model
Enforce invariants at **construction** and on **every state transition** so invalid states are unrepresentable (including in tests):
1. **Guarded Construction:** Private constructor + static `Create(...)` factory returning `Result<T>` (expected violations) or throwing `DomainException` (programming errors).
2. **Value Objects for Local Constraints:** Push format/range/normalization rules (`Email`, `Money`, `DateRange`) into immutable Value Object factories.
3. **Guarded State Transitions:** Private setters; every mutation runs through an explicit business method (`MarkPaid()`, `Ship()`, `Cancel()`) that validates preconditions and mutates atomically (compute fallible values *before* mutating collections/properties).
4. **Retained Boundary Guards:** An always-valid model eliminates repeated format/invariant checks inside the domain, but you **must keep** boundary FluentValidation (UX field errors), runtime null guards, repository not-found checks, database constraints (legacy rows/imports bypass factories), and optimistic concurrency tokens.

### 4.3 Entities vs. Value Objects & Strongly Typed IDs

| Aspect | Entity | Value Object |
| :--- | :--- | :--- |
| **Identity & Equality** | Persistent identity (`Id`). Compare by **type + Id** (`GetType() == other.GetType() && Id == other.Id`) so `Order` and `Customer` with identical GUIDs never equal. | No identity; interchangeable. Compare by **all constituent attribute values** (`sealed record` or `GetAtomicValues()`). |
| **Mutability** | Controlled mutability via domain methods preserving identity. | **Strictly immutable.** Operations return new instances; replace whole reference on parent. |
| **C# Pitfall** | Default class equality is reference equality; override `Equals`/`GetHashCode`. | Positional records allow `with` expressions to bypass validation, so use **get-only properties** (`public DateOnly Start { get; }`) with a validated constructor/factory. Records with `List<T>` fields compare lists by reference, so implement manual `SequenceEqual` + `HashCode`. |

#### Strongly Typed IDs (`OrderId`, `CustomerId`)
* **Purpose:** Eliminate Primitive Obsession (swapping `Guid` parameters becomes a compile-time error). Use for multi-ID methods and DDD aggregate ID references; skip for trivial CRUD.
* **Implementation:** `public readonly record struct OrderId(Guid Value)` (value equality, zero heap allocation when unboxed; consider `Guid.CreateVersion7()` on .NET 9+ where DB index ordering benefits).
* **Empty-Struct Gotcha:** `default(OrderId)` and `new OrderId[1]` produce `Guid.Empty` without invoking constructors. **Mitigations:** Validate `id.Value == Guid.Empty` at API/factory boundaries, or use a `sealed record` class inheriting `TypedId<TSelf>` (heap-allocated, enables inheritance and C# nullable reference warnings).
* **Required Boundary Wiring:**
  * **EF Core:** `HasConversion(id => id.Value, v => new OrderId(v)).ValueGeneratedNever()` (or globally via `DbContext.ConfigureConventions` using `ValueConverter<OrderId, Guid>`; note `ConfigureConventions` replaces conversions, not `ValueGeneratedNever`).
  * **JSON:** Custom `JsonConverter<T>` registered via `ConfigureHttpJsonOptions` (Minimal APIs) and/or `AddControllers().AddJsonOptions(...)` (MVC; options are separate).
  * **Routes/Query Strings:** Implement `IParsable<T>` (`Parse` + `TryParse`) for automatic Minimal API and Controller route binding.
  * **Boilerplate Reduction:** Use the `StronglyTypedId` source generator (`Template.Guid`, `"guid-efcore"`) when many IDs exist; start with core aggregates (`OrderId`, `CustomerId`) first.

---

### 4.4 Aggregates, Aggregate Roots & Encapsulated Collections

#### Vaughn Vernon's 4 Rules of Aggregate Design
1. **Protect Business Invariants Inside Boundaries:** Group *only* the state that must remain immediately consistent in one transaction (e.g., `Order` + `LineItems` so `TotalAmount` always matches items). Compute fallible values *before* mutating state.
2. **Design Small Aggregates:** Avoid bloated root graphs (`Customer` holding `Orders`, `Addresses`, `Cart`, `Loyalty`) that bloat queries and trigger concurrency conflicts. Ask: *"What is the smallest unit I can lock without breaking invariants?"*
3. **Reference Other Aggregates by Identity:** Store `CustomerId`, never a direct `Customer` navigation property. Load secondary aggregates explicitly in the Application layer.
4. **Update Other Aggregates via Eventual Consistency:** Default to **one aggregate per transaction**; emit domain events (persisted via Outbox) to update other aggregates (`OrderCompleted` → `LoyaltyAccount.AddPoints`) with idempotent handlers. *Exception:* If the business cannot tolerate an intermediate state, a multi-aggregate atomic transaction is permissible as a conscious tradeoff, though you should revisit boundaries if this happens frequently.

#### Aggregate Root Gatekeeper & Child Entity Protection
* **External Access Through Root Only:** Commands never load/mutate child entities directly (`_lineItemRepo.GetByIdAsync` is forbidden). One repository per Aggregate Root on the command side (repositories must `Include` children required to enforce invariants; read queries may project children directly).
* **Child Mutability Lockout:** Give child entities (`LineItem`) `internal` constructors and `internal` mutation methods (`internal void IncreaseQuantity(int amount)` using `checked` arithmetic), plus a `private` parameterless constructor for EF Core. Remember: `internal` restricts callers outside the Domain assembly, so routing through the root remains a design rule inside Domain.
* **Concurrency Protection:** In-memory guards cannot stop concurrent requests. Configure an EF Core concurrency token (`xmin` in PostgreSQL, `rowversion` in SQL Server) on the aggregate root, and ensure child-only edits bump the root's concurrency token/version.

#### Collection Encapsulation Rules
* **Never expose `List<T>` or raw `IReadOnlyList<T> => _list`:** Returning `_lineItems` directly as `IReadOnlyList<T>` allows callers to cast `((List<LineItem>)order.LineItems).Clear()` and bypass invariants.
* **Correct Read-Only Wrappers:**
  * `List<T>` → `public IReadOnlyList<T> Items => _items.AsReadOnly();` (returns `ReadOnlyCollection<T>`; cannot cast back).
  * `HashSet<T>` → instantiate with `ReferenceEqualityComparer.Instance` (prevents mutable child fields from corrupting hash buckets); expose `_items.AsReadOnly()` (`ReadOnlySet<T>` on .NET 9+) or immutable snapshot/defensive copy on older runtimes.
  * `Dictionary<TKey, TValue>` → `new ReadOnlyDictionary<TKey, TValue>(_dict)`.
* **EF Core Hydration:** Configure `builder.Navigation(o => o.LineItems).HasField("_lineItems").UsePropertyAccessMode(PropertyAccessMode.Field);` and explicitly `.Include(o => o.LineItems)` when loading aggregates for commands.

---

### 4.5 Business Rules, Smart Enums & Validation Rubric

#### Input Validation vs. Business Rules (Invariants)
| Layer | Question Answered | Tool / Mechanism | Examples |
| :--- | :--- | :--- | :--- |
| **Input Validation** *(Application/API Boundary)* | Is the incoming request well-formed? | FluentValidation (`ValidationBehavior` or Endpoint Filter) | Required fields, string length, email syntax, `Quantity > 0`. |
| **Business Rules / Invariants** *(Domain Layer)* | Is this operation allowed given current domain state? | Entities, Value Objects, Rule Objects, Factories | "Cannot cancel shipped order"; "Meeting at capacity"; "Cancelled customer cannot order". |

* **Intentional Overlap Allowed:** Boundary validators may duplicate structural checks (e.g., non-empty email) for fast, field-level HTTP 400 errors. The Domain **never** relies on boundary validation having run (background jobs/consumers bypass HTTP).
* **Async Validators Warning:** Use FluentValidation `MustAsync` (DB lookups) sparingly; prefer checking DB state (stock, uniqueness) inside the handler/domain where transactions and error types are controlled.

#### 5 Implementation Patterns for Business Rules in C#
| Pattern | Mechanics | Pick When |
| :--- | :--- | :--- |
| **1. Guard Clauses** | `if (...) throw new DomainException(...)` | 1–2 simple checks or unreachable programmer errors. |
| **2. Business Rule Objects** | `IBusinessRule { string Message; bool IsBroken(); }` + `Entity.CheckRule(rule)` throwing `BusinessRuleValidationException`. | Complex rules reused across multiple operations or needing isolated unit tests with named failure semantics. |
| **3. Result-Based Validation** | Return `Result.Failure(OrderErrors.NotDraft)` with typed `Error(Code, Description, Type)`. | Expected business outcomes callers must handle (note: C# does not force callers to inspect return values). |
| **4. Value Objects** | Private constructor + static `Create(...)` enforcing structural/multi-property rules (`Money`, `EmailAddress`, `DateRange.Overlaps`). | Constraints on values themselves (note: `MailAddress.TryCreate` validates syntax only, not deliverability/ownership). |
| **5. Factory Methods** | Private constructor + `Meeting.Create(...)` validating creation invariants. | Entity/aggregate initialization rules. |

* **Smart Enumerations (`Enumeration<TEnum>`):** Replace plain `enum` when states carry behavior/transition rules (`OrderStatus.CanTransitionTo(next)`). Persist via EF Core `.HasConversion(s => s.Name, n => OrderStatus.FromName(n))`.

---

### 4.6 Factories in DDD
| Factory Type | Placement | Use When | Skip When |
| :--- | :--- | :--- | :--- |
| **Static Factory Method** (`Order.Create(...)`) | On Aggregate Root / Value Object | Default for invariant validation, defaults, child creation, raising creation events. | Trivial property assignment with no invariants or events (use plain constructor). |
| **Aggregate-as-Factory** (`cart.AddItem(...)`, `auction.PlaceBid(...)`) | On owning/controlling Aggregate Root | Creating internal children (`CartItem`) or producing a secondary aggregate governed by parent rules (`Bid`). Note: returning a new aggregate does not persist it; handle multi-aggregate atomicity/concurrency explicitly. | Unrelated aggregate creation. |
| **Separate Factory Class** (`OrderFactory.CreateAsync(...)`) | **Application Layer** (if async/repo I/O) or **Domain Layer** (if pure domain) | Creation requires async calls, repository lookups (e.g., authoritative catalog prices; never trust client prices), external pricing services, or complex multi-object coordination. Aggregate `Create()` must still enforce final invariants. | Pure synchronous single-aggregate creation. |
| **Simple Polymorphic Factory** (`IAccountFactory`) | Domain / Application | Selecting concrete subtypes (`CheckingAccount`, `SavingsAccount`) via enum/type switch. | Single concrete type. |

---

### 4.7 Domain Services vs. Application Services

**One-Line Rule:** *Application Services orchestrate use cases; Domain Services make business decisions.*

| Criterion | Application Service (or Command Handler) | Domain Service |
| :--- | :--- | :--- |
| **Layer** | `Application` | `Domain` |
| **Responsibility** | Load aggregates, call domain, manage transactions, save via `IUnitOfWork`, trigger external side effects (emails/events). Contains **zero** business rules. | Stateless business logic spanning multiple aggregates (`MoneyTransferService`), shared domain policies (`PricingService`), or domain rules requiring read lookups (`CustomerUniquenessChecker`). |
| **Inputs / Outputs** | Commands, Queries, primitive IDs, DTOs, `Result<T>`. | Domain Entities, Value Objects, Domain Facts, `Result`. |
| **Dependencies** | Repositories, Domain Services, Infrastructure abstractions (`IEmailService`, `IUnitOfWork`). | Domain types only (+ sparingly, read-only domain-defined repository interfaces). Never HTTP, caching, logging, or transaction managers. |
| **3-Question Code-Review Test** | (1) Does it coordinate I/O/transactions? (2) Does it read like plumbing ("load, save, publish")? (3) Do tests verify call orchestration? → **Application.** | (1) Pure decision/policy? (2) Would a domain expert nod when read aloud ("refuse transfer if insufficient funds")? (3) Do tests verify decisions with plain domain objects? → **Domain.** |

* **Fallback Discipline:** Always try placing behavior on an **Entity** or **Value Object** first; use a Domain Service only when logic does not naturally belong to one type. All logic in services = Anemic Domain Model.
* **Uniqueness & Atomicity Caveat:** Domain services do not provide database atomicity or concurrency isolation. A uniqueness precheck (`IsEmailUniqueAsync`) is advisory; always back it with a **unique database index** on normalized values and handle duplicate-key conflicts on save.
* **DI Lifetime:** `Scoped` when depending on scoped repositories; pure stateless services can be `Scoped`, `Transient`, `Singleton`, or instantiated directly.

---

### 4.8 Specification Pattern & EF Core Querying
Encapsulates reusable query `Expression<Func<T, bool>>` criteria, `Includes`, ordering (`OrderBy` / `OrderByDescending` + unique `ThenBy(x => x.Id)` tie-breaker for reliable offset pagination), and `Skip`/`Take` paging into named classes translated to `IQueryable<T>` by a `SpecificationEvaluator`.

* **Use When:** Multiple handlers share complex query criteria; dynamic filter composition (`And`/`Or` via `ExpressionVisitor` parameter replacement) is needed; keeping repositories generic; domain needs identical criteria evaluated in memory via `IsSatisfiedBy(entity)` (cache `Criteria.Compile()` per instance; avoid provider-only functions like `EF.Functions.Like` in dual-use specs).
* **Skip When:** Queries are one-liners, unique to a single handler, or **CQRS read queries** projecting directly to DTOs (specifications encourage wasteful entity-shaped reads with change tracking; if used for reads, add `AsNoTracking` or drop specifications for `Select` projections).
* **Build vs. Buy:** Hand-roll to learn mechanics; use **`Ardalis.Specification`** + `Ardalis.Specification.EntityFrameworkCore` in production.
* **Evaluator Guardrails:** Enforce `criteriaOnly: true` for `CountAsync` (so paging does not cap total count); forbid simultaneous `OrderBy` and `OrderByDescending`; require ordering before `ThenBy` or `Skip`/`Take`.

---

### 4.9 Persistence Ignorance & EF Core Value Object Mapping

#### Practical Persistence Ignorance Line
* **Non-Negotiable:** Zero `Microsoft.EntityFrameworkCore` or `[Table]`/`[Column]`/`[Index]`/`[Required]` attributes in `Domain`; zero public setters added for the ORM; zero database-only properties (use **Shadow Properties** for FKs like `"order_id"` and `CreatedAt`/`ModifiedAt` populated via `SaveChangesInterceptor`).
* **Accepted Pragmatic Compromises:** Private parameterless constructors (EF Core constructor binding works for mapped scalars/converted typed IDs, *not* navigations or complex properties); EF-compatible backing collections (`List<T>`); explicit aggregate loading (avoid proxy lazy loading); DB constraints + rehydration policies for legacy/imported rows that bypass factories; avoiding separate Persistence DTO models unless an EF mapping constraint actively harms the domain model.

#### EF Core Value Object Mapping Decision Matrix
| Strategy | EF Core API | Best For | Key Constraints / Version Rules |
| :--- | :--- | :--- | :--- |
| **Value Conversion** | `HasConversion(...)` or `ConfigureConventions` (`ValueConverter<T, P>`) | Single-property VOs (`Email`, `PhoneNumber`, Strongly Typed IDs, Smart Enums). | Cannot translate member access inside converted object into SQL (compare `c.Email == email`, not `c.Email.Value.EndsWith(...)`). |
| **Complex Type** *(EF Core 8+)* | `ComplexProperty(...)` / `ComplexCollection(...).ToJson()` *(EF 10)* | Multi-property VOs without identity (`Money`, `Address`, `FullName`). Instances can be shared safely. | No separate tables or entity navigations. **EF 8/9:** non-null only. **EF 10:** supports optional complex properties (requires ≥1 required member to distinguish null object from null fields) and JSON collections. |
| **Owned Type** | `OwnsOne(...)` / `OwnsMany(...)` | Nullable multi-property VOs on EF 8/9; collections in separate table (`OwnsMany` + shadow `Guid` key to avoid composite identity issues on SQLite) or JSON column (`ToJson()`). | Hidden entity key; **same immutable VO instance cannot be shared across two owners** (clone via `with { }`). Never apply `ToTable` and `ToJson` to the same collection. |

---

### 4.10 Event Sourcing Decision & Implementation Rubric
* **Adopt Only When:** Complete auditable business history, temporal queries, or deterministic replay justifies storage, schema evolution, projection recovery, and operational complexity. Default to state-based aggregates when only current state matters.
* **Core Mechanics:**
  1. **Command → Validate → `Raise` → `Apply` → `_pending`:** Validation runs *only* on new commands. `Apply(event)` mutates state deterministically (zero timestamps, I/O, or external calls) and is shared by both live execution and `Rehydrate(history)`.
  2. **Versioning & Optimistic Concurrency:** Track last *committed* `Version` (`-1` = empty stream, `0` = first event). Advance `Version` only in `MarkCommitted()` after a successful atomic append. Durable stores (e.g., PostgreSQL) enforce a unique `(stream_id, version)` constraint and verify `actualVersion == expectedVersion` in one transaction. On conflict, discard stale aggregate, reload, and re-evaluate command. Distinguish version-conflict DB errors from auth/network errors (EF Core throws provider-specific exceptions on unique-key insert violations, not `DbUpdateConcurrencyException`).
  3. **Idempotent Projections:** Pure fold over events; ignore `stored.Version <= view.Version`, reject gaps (`stored.Version != view.Version + 1`). Durable projectors must commit read-model updates **and** stream/global checkpoint in the same transaction before acknowledging delivery.
  4. **Schema Evolution & Retries:** Persist stable event type names + schema versions (never CLR assembly-qualified names); use upcasters for evolving schemas; use command IDs/deduplication for ambiguous post-commit network timeouts.
  5. **Snapshots (Optional Optimization):** Introduce *only* after measuring load latency. Store full aggregate state + committed `Version` (never pending events) + snapshot format version. Restore state, set `Version = snapshot.Version`, and replay only events with `Version > snapshot.Version`. Treat snapshots as disposable/rebuildable.
* **Production Tooling:** Never use an in-memory store in production; evaluate **Marten** or a dedicated event store.

---

## 5. Cross-Cutting Concerns & Execution Patterns

### 5.1 Pipeline Behaviors & Handler Decorators
Keep handlers focused purely on use-case orchestration by wrapping them in open generic cross-cutting wrappers.
* **MediatR (`IPipelineBehavior<TRequest, TResponse>`) vs. Scrutor Decorators:** Given MediatR's commercial licensing, plain `ICommandHandler<T, R>` / `IQueryHandler<T, R>` interfaces + `Scrutor` (`services.Decorate(...)`) achieve identical results without the MediatR dependency.
* **Selective Targeting:** Constrain behaviors via marker interfaces (`where TRequest : ICommand<TResponse>`, `ICacheable`, `ITransactional`) so behaviors bypass non-matching requests.
* **Registration & Execution Order (Outside-In, Order Matters):**
  1. `LoggingBehavior` (outermost: captures total elapsed time including validation/caching/transactions).
  2. `AuthorizationBehavior` (reject unauthorized callers before doing work).
  3. `ValidationBehavior` (must run *before* caching so invalid requests never hit cache and failures never get cached).
  4. `CachingBehavior` (queries only; **guard against caching failed `Result` responses**).
  5. `TransactionBehavior` (opt-in transactional commands only; innermost wrapper around handler).
* **Registration Pitfall:** Use `cfg.AddOpenBehavior(typeof(LoggingBehavior<,>))` inside `AddMediatR` (plain `AddBehavior` fails on open generics). Keep pipeline depth small (avoid 10-layer debugging sprawl). Avoid `BaseHandler` inheritance hierarchies for cross-cutting concerns.

### 5.2 Exception Handling & Functional Result Pattern
| Failure Category | Mechanism | Layer Handling | HTTP Mapping |
| :--- | :--- | :--- | :--- |
| **Invalid Input** | `ValidationBehavior` → `Result.Failure(ValidationError)` (or `ValidationException`) | Application / Presentation | `400 Bad Request` (ValidationProblem) |
| **Missing Entity** | Handler → `Result.Failure(NotFound)` | Application → Presentation | `404 Not Found` |
| **Expected Business Conflict / Forbidden** | Handler / Domain → `Result.Failure(Conflict / Forbidden)` | Application → Presentation | `409 Conflict` / `403 Forbidden` |
| **Domain Invariant Violation / Bug** | Domain → `throw new DomainException(...)` | Global `IExceptionHandler` | `400 Bad Request` (or `500` if treated as bug) |
| **Infrastructure / Unhandled Failure** | Propagates untouched | Global `IExceptionHandler` | `500 Internal Server Error` (generic message; **never leak stack traces/internal details in production**) |

* **Uniform Output Shape:** Map both `Result.ToProblemDetails()` and `GlobalExceptionHandler` (`IExceptionHandler`, registered with `AddExceptionHandler<T>()` + `AddProblemDetails()` and `app.UseExceptionHandler()` at top of pipeline) to **RFC 9457 Problem Details** (`application/problem+json`).

### 5.3 Authentication & Authorization Rubric
**Core Split:** Authentication (*"Who are you?"*) = Infrastructure plumbing. Authorization (*"Can you do this?"*) = Business logic spanning Presentation, Application, and Domain.

| Layer | Responsibility | Implementation |
| :--- | :--- | :--- |
| **Infrastructure** | Identity verification & claims extraction | `AddJwtAuthentication(...)`; `CurrentUserService` (`IHttpContextAccessor`); `IClaimsTransformation` to normalize external IdP role/permission claims. |
| **Presentation** | Coarse HTTP gate | `[Authorize]` / `RequireAuthorization()` for "must be authenticated" & OAuth scope checks; translate `ForbiddenAccessException` → `403`. |
| **Application** | Fine-grained permission/role enforcement across **all** entry points (HTTP, jobs, consumers, tests) | `ICurrentUserService` interface (`UserId`, `Email`, `Roles`, `Permissions`, `IsAuthenticated`). Enforce via handler checks (simple) or `[Authorize(Permission = "orders:approve")]` + `AuthorizationBehavior` (declarative/reusable). |
| **Domain** | Resource-based ownership/membership rules | Entity methods (`project.IsOwner(userId)`, `project.IsMember(userId)`). |

* **Critical Gotchas:**
  1. **JWT `sub` Remapping:** ASP.NET Core remaps `sub` → `ClaimTypes.NameIdentifier` by default. If `options.MapInboundClaims = false`, read `"sub"` directly or `UserId` silently falls back to `Guid.Empty`.
  2. **Background Job / Consumer `HttpContext == null`:** Outside HTTP, `IHttpContextAccessor.HttpContext` is `null`, causing `Guid.Empty` audit trails. **Fix:** (a) Pass acting `UserId` explicitly in message/job payloads (default; survives serialization), or (b) register a worker-specific `ICurrentUserService` (system account) for scheduled cleanups. Fail loudly instead of returning `Guid.Empty` when a real user is required.

### 5.4 Logging Strategy Rubric
* **Layer Boundaries:**
  * **Domain:** Zero `ILogger`. Emit domain events; log in event handlers if needed.
  * **Application:** Single `LoggingBehavior` logs entry, exit, duration, slow-request warnings (`>500ms`), and `Result.IsFailure` errors. Never catch/log exceptions here (prevents duplicate logging).
  * **Infrastructure:** Inject `ILogger<T>` directly; log before and after external I/O calls. Never log-and-rethrow (let Global Exception Handler log once with full stack trace).
  * **Presentation:** `UseSerilogRequestLogging` (enriched with `UserId`/correlation ID) + single error log in `GlobalExceptionHandler`.
* **Destructuring / PII Danger:** `{@Request}` serializes entire objects including passwords/tokens (`[JsonIgnore]` is ignored by Serilog). **Fix:** Default to logging `{RequestName}` only, opt in to safe properties, or mask via `Destructurama.Attributed` (`[property: NotLogged]`) / Serilog destructuring policies.
* **Log Level Discipline:** `Trace` (never prod) | `Debug` (dev) | `Information` (normal ops/use cases) | `Warning` (slow/degraded/retries) | `Error` (failed ops/unhandled exceptions) | `Critical` (startup failures/data corruption).

### 5.5 Transaction Management Rubric
**Core Principle:** Atomicity is a **use-case (business) property**, so the `Application` layer owns the transaction boundary, `Infrastructure` implements EF Core mechanics, and `Domain`/Controllers/Repositories never start or commit transactions.

| Rank | Strategy | Scope & Implementation | Verdict |
| :--- | :--- | :--- | :--- |
| **1 (Default, ~90% of cases)** | **Single `IUnitOfWork.SaveChangesAsync` per Use Case** | `AppDbContext : DbContext, IUnitOfWork`. EF Core automatically wraps all tracked changes (plus pre-save interceptor outbox rows) in one DB transaction. **Hard Rule:** Repositories must *never* call `SaveChangesAsync`. | Best default; zero explicit transaction boilerplate. |
| **2 (Multi-Flush / Mixed Writers)** | **Explicit `ITransactionManager`** | Application defines `ExecuteInTransactionAsync(Func<CancellationToken, Task>)`. Infrastructure wraps `BeginTransactionAsync` inside `dbContext.Database.CreateExecutionStrategy()` (for connection resiliency). Wrap *only* the atomic block. | Use for generated IDs needed mid-use-case or mixing EF Core + Dapper/ADO.NET (**Gotcha:** Dapper must explicitly share `dbContext.Database.GetDbConnection()` and `CurrentTransaction.GetDbTransaction()`). |
| **3 (Blanket Enforcement)** | **Opt-In `TransactionBehavior`** | Constrained via `where TRequest : ITransactionalCommand` (never wrap queries). Lives in Infrastructure if referencing `DbContext` directly, or Application if using `ITransactionManager`. | Use rarely. Holds locks across external network calls and encourages sloppy multi-`SaveChanges` handlers. |

* **Avoid as Defaults:**
  * `TransactionScope`: Silent failure if `TransactionScopeAsyncFlowOption.Enabled` is forgotten across `await`; risks distributed transaction escalation; hidden ambient state.
  * **Transaction-per-HTTP-Request Middleware:** Wraps read-only GETs, holds locks for entire HTTP pipeline, decouples atomicity from business use cases.

### 5.6 Caching Strategy Rubric
**Core Split:** Mechanism (Redis, `HybridCache`, `IMemoryCache`, serialization) = Infrastructure behind Application-owned `ICacheService`. Policy (what to cache, TTL/staleness tolerance, eviction rules) = Application. Domain = 100% ignorant.

| Approach | Mechanism | Best For | Tradeoffs / Pitfalls |
| :--- | :--- | :--- | :--- |
| **1. Repository Caching Decorator** (`Scrutor.Decorate`) | Wraps `IProductRepository` in `CachedProductRepository`; reads check cache, `UpdateAsync` evicts key. | Uniform entity-by-ID lookups; zero handler changes; 1-line rollback. | TTL lives in Infra; in-memory cache shares mutable entity instances across requests; encapsulated domain entities with private setters may fail JSON round-tripping in Redis. |
| **2. Query Caching Pipeline Behavior** (`ICachedQuery`) | Query declares `CacheKey` + `Expiration`; `QueryCachingBehavior<TRequest, TResponse>` caches response DTOs. | CQRS read models & composed projections (flat DTOs serialize cleanly; staleness policy visible on query). | Must explicitly avoid caching failed `Result` objects; requires separate eviction strategy. |

* **Invalidation & Guardrails:**
  * Centralize eviction in **Domain Event Handlers** (`ProductUpdatedDomainEvent` → `RemoveAsync("products:{id}")` + `RemoveByPrefixAsync("catalog:")`) rather than scattering eviction calls across command handlers.
  * **Always set a TTL** even when using explicit invalidation (safety net for missed eviction paths).
  * **The Flush Test:** If flushing Redis alters any business outcome (beyond latency), caching has leaked into business logic; push it back out.

### 5.7 Background Jobs Rubric
**Placement Rule:** Business jobs are **entry points** (same ring as HTTP controllers). The job schedules/triggers; business logic lives in an Application-layer command handler (enabling unit testing with `TimeProvider`, reuse from admin endpoints, and full pipeline behaviors). *Boundary exception:* Purely technical infrastructure jobs (e.g., Outbox processor) stay entirely in Infrastructure.

| Option | DI & Scoped Wiring | Use When | Critical Safeguards |
| :--- | :--- | :--- | :--- |
| **`BackgroundService` + `PeriodicTimer`** | Singleton lifetime: **must** inject `IServiceScopeFactory` and create a fresh scope per tick to resolve scoped `ISender`/`DbContext` (direct injection throws or leaks one `DbContext` forever). | Simple fixed-interval single-instance polling. | Wrap tick body in `try/catch (Exception ex) when (ex is not OperationCanceledException)`, because an unhandled exception kills the job and (since .NET 6 default `BackgroundServiceExceptionBehavior`) **crashes the entire host**. Propagate `stoppingToken`. |
| **Quartz.NET (`Quartz.Extensions.Hosting`)** | MS DI integration resolves `IJob` from a fresh scope per execution; inject `ISender` directly. | Cron schedules, job persistence, clustered multi-instance environments, overlap protection (`[DisallowConcurrentExecution]`, `WaitForJobsToComplete = true`). | Configure clustering/persistence when running multiple app replicas. |

---

## 6. Event-Driven Architecture, Data Isolation & Distributed Workflows

### 6.1 Domain Events vs. Integration Events
| Dimension | Domain Event | Integration Event |
| :--- | :--- | :--- |
| **Scope** | Internal to one Bounded Context / Module. | Crosses Bounded Context / Module / Service boundaries. |
| **Transport** | In-memory (`IMediator`, custom dispatcher). | In-process `IEventBus` (Modular Monolith) or Message Broker (RabbitMQ, Azure Service Bus, SQS). |
| **Consistency & Timing** | Strong consistency (same transaction); immediate/synchronous. | Eventual consistency; asynchronous delay. |
| **Failure Handling** | DB changes roll back atomically with transaction. | Requires Outbox, retries, Dead-Letter state, and Idempotent Consumers / Inbox. |
| **Contract Schema** | Internal; refactor freely. | Public versioned API contract: **minimal fields, primitive types only** (never leak `Order`/`Customer` domain types). |

* **Standard Cross-Boundary Flow:** Aggregate raises Domain Event → Domain Event Handler runs in same transaction → translates to minimal Integration Event → writes to Outbox table → Background Worker publishes to bus/broker → External Consumer deduplicates via Inbox and processes.
* **EF Core Interceptor Dispatch Timing:**
  * `SavingChangesAsync` (**before** commit): Handler changes tracked by EF Core (including Outbox inserts) commit atomically in the same DB transaction. Non-DB external calls do *not* roll back.
  * `SavedChangesAsync` (**after** commit): Safe only for transaction-independent side effects. **Never write Outbox rows here** (reintroduces the dual-write problem).
* **In-Process MediatR Gotcha:** `IPublisher.Publish` executes handlers **synchronously in the caller's request scope**, so a slow or throwing subscriber blocks/fails the publisher. Code is decoupled, runtime is *not*; add Outbox when runtime decoupling and reliability are needed.

### 6.2 Outbox Pattern & Idempotent Consumers (Inbox)
* **The Dual-Write Problem:** Writing to DB + publishing to broker lacks a shared transaction (DB succeeds + broker fails = ghost orders; broker succeeds + DB fails = phantom events). Retries lose messages on process crash; 2PC is slow/unsupported by RabbitMQ & Kafka; publish-first is strictly worse.
* **Outbox Solution:** Persist business entity + `OutboxMessage` (`Id`, `Type`, `Content`, `OccurredOnUtc`, `ProcessedOnUtc`, `RetryCount`, `Error`, `FailedOnUtc`) in **one local DB transaction** (via `InsertOutboxMessagesInterceptor`). A polling `BackgroundService` (using `IServiceScopeFactory`) deserializes and publishes unprocessed batches.
  * **Type Resolution Gotcha:** `Type.GetType(fullName)` fails across assemblies; resolve via `contractsAssembly.GetType(type)` or store `AssemblyQualifiedName`.
  * **Ordering Gotcha:** Single worker ordered by `OccurredOnUtc` preserves order until a message fails and retries later. Stop batch on first failure if strict ordering is required; at scale/broker level use partition keys or per-aggregate sequencing.
  * **Error/DLQ Handling:** Increment `RetryCount`; after max retries (e.g., 3), mark `FailedOnUtc` + `ProcessedOnUtc` for manual dead-letter inspection.
* **Delivery Guarantee & Idempotency:** Outbox guarantees **at-least-once delivery** (crash after publish, before marking processed = duplicate publish). Consumers **must be idempotent**:
  * Use `EventId` / `MessageId` in an **Inbox** table or atomic DB unique constraint (`SaveIfAbsentAsync` on source key; never separate existence check + insert under concurrency).
  * Commit Inbox marker + local state change + any outgoing Outbox messages in **one transaction**.
* **Skip Outbox When:** Fire-and-forget telemetry/analytics where losing events is acceptable, or Change Data Capture (CDC) already tails the DB log.

### 6.3 Modular Monolith Data Isolation Rubric
| Dimension | Schema-Per-Module *(Default Starting Point)* | Database-Per-Module *(Graduation Target)* |
| :--- | :--- | :--- |
| **Isolation** | Logical (`catalog.products`, `ordering.orders`) inside 1 DB. | Physical (separate DBs / servers). |
| **EF Core Wiring** | Separate `DbContext` per module; `modelBuilder.HasDefaultSchema("catalog")` + **separate migrations history table** (`MigrationsHistoryTable("__EFMigrationsHistory", "catalog")`); always pass `--context` in EF CLI. | Separate connection string per module (`CatalogDb`, `OrderingDb`); independent `MigrateAsync()`. |
| **Cross-Module Tx** | Physically possible, **strictly discouraged** (locks across modules block future extraction). | Impossible by construction (enforces Outbox/Saga). |
| **Ops & Local Dev** | 1 DB, 1 connection string, 1 backup, 1 connection pool. | $N$ DBs, $N$ backups, $N$ connection pools (monitor total connections). |
| **Performance** | Shared CPU, memory, I/O (noisy neighbor risk). | Isolated hardware resources when hosted on separate servers. |

* **Graduation Triggers (Schema → Database):** (1) Independent scaling for asymmetric read/write load; (2) Per-module backup/restore needed; (3) Noisy-neighbor degradation; (4) Active preparation to extract a microservice.
* **Hard Enforcement:** Assign each module a **distinct database user** restricted strictly to its own schema/database so raw SQL cross-schema joins fail immediately with permission errors.

### 6.4 Process Manager vs. Saga Pattern
**Conceptual Distinction (Orthogonal Concerns):**
* **Saga:** Coordinates a multi-service/module business transaction as local commits + **compensating transactions** (semantic undo, *not* DB rollback; e.g., refunding a captured payment is a new transaction). Can be choreographed or orchestrated.
* **Process Manager:** Stateful coordinator (persisted state machine) that consumes events, tracks progress, and emits the next command (branching, timeouts, escalation). Does not inherently require compensation.
* **Overlap:** An **orchestrated saga** commonly uses a **process manager** to drive forward steps and compensations (e.g., MassTransit and Wolverine persisted state machines fulfill both roles). Keep two design questions distinct: (1) *How do we coordinate?* (orchestration vs. choreography) and (2) *How do we recover from partial failure?* (retry, compensate, escalate).

| Dimension | Choreographed Saga | Orchestrated Saga (Process Manager) |
| :--- | :--- | :--- |
| **Workflow State** | Implicit across participants (no central state). Ops must correlate events across services to see where an order is stuck. | Explicit, queryable persisted state machine (`OrderSaga` table) exposing current step, timestamps, deadlines, and failure reason. |
| **Control Flow** | Distributed event reactions; business process scattered across handlers. | Explicit, centralized in one orchestrator class; participants know nothing about the workflow. |
| **Use When** | 2–3 linear steps, low failure stakes, no branching or timeouts. | **3+ modules/services**, branching logic, timeouts, human steps, financial operations, or operational need to inspect/unstick workflows. |
| **Skip When** | Complex branching or multi-step compensations. | Simple 2-module interactions (use direct module contract calls + error handling instead). |

#### Saga / Process Manager Implementation & Reliability Rules
1. **Capture Required State Upfront:** Store cross-step data (e.g., `TotalAmount`) in saga state at start; intermediate modules (e.g., Inventory) do not know order totals.
2. **State Persistence Ordering:**
   * *Forward steps:* Persist state transition **before** issuing the next command (crash leaves saga parked in a known state recoverable by timeout, rather than executing an untracked charge).
   * *Compensation steps:* Execute idempotent compensation (e.g., `ReleaseStockAsync`) **before** saving the compensated/failed state so a mid-failure crash retries compensation.
   * *Message-driven atomic durability:* Persist inbox record, updated workflow state, and outgoing commands/events in **one DB transaction** via a durable **Outbox** (never an in-memory outbox).
3. **Pivot-Point Ordering:** Place non-compensatable/irreversible actions (sending emails, regulatory submissions) **last** in the workflow. Design compensations with domain experts (refunds carry fees, partial rules, and time windows) and add retry/manual-recovery states if compensation itself fails.
4. **Idempotency & Concurrency:**
   * Guard every saga handler against unexpected `saga.State` so duplicate events cannot re-trigger completed steps.
   * Make every participant command idempotent using stable operation IDs (prevents double-charging or double-reserving on timeout retries).
   * Add a concurrency token (`xmin` in PostgreSQL, `rowversion` in SQL Server) or per-instance locking to the saga row; on `DbUpdateConcurrencyException`, **reload and re-evaluate** the event rather than blindly resending commands.
5. **Routing & Tooling:** Ensure every saga integration event has a registered handler (enforce via architecture test, since a missing registration permanently stalls the saga). Prefer **MassTransit** state machines (supports persistence, concurrency, timeouts, and in-memory transport inside a monolith) over hand-rolled orchestrators in complex systems.

---

## 7. Testing & Architecture Enforcement Rubric

### 7.1 Testing Strategy by Layer & Architecture Style

| Test Type | Target | Dependencies & Tooling | Purpose & Speed |
| :--- | :--- | :--- | :--- |
| **Domain Unit Tests** | Entities, Aggregates, Value Objects, Business Rule Objects, Domain Services | Plain C# objects only; zero mocks, zero DB, zero HTTP. Name tests in Ubiquitous Language so domain experts can validate them. | Verify invariants, state transitions, and pure domain policies. Microseconds. |
| **Validator Unit Tests** | FluentValidation `AbstractValidator<T>` | Direct instantiation + FluentValidation `TestValidate(...)` helpers. | Verify input rules in isolation. Microseconds. |
| **Handler / Use Case Unit Tests** | Application Command/Query Handlers | Mock `ICurrentUserService`, `TimeProvider`, repositories (CA) or in-memory `DbContext` (VSA; caveat: does not enforce DB constraints or translate real SQL). | Fast business-flow feedback without HTTP/scheduler overhead. Milliseconds. |
| **Vertical Slice / Functional Integration Tests** | Full feature slice (`HTTP → Routing → Validation → Handler → Real DB`) | `WebApplicationFactory<Program>` + **Testcontainers** (e.g., `postgres:16-alpine`) + migrations + **Respawn** (DB reset). Mirror `Features/` folder layout 1:1. | Proves routing, model binding, serialization, validation wiring, and real SQL queries together. High confidence; replaces brittle mock-heavy layered test pyramids. |
| **Infrastructure Integration Tests** | Repositories, EF Core mappings (private setters, backing fields, value converters, concurrency tokens), Redis, Brokers, Outbox | **Testcontainers** against real PostgreSQL/Redis/RabbitMQ containers. | Proves ORM materialization, SQL translation, unique indexes, and external adapters work. |
| **Background Job Tests** | Use case handler + thin job shell | Unit test the Application command handler with `TimeProvider`; at most a smoke test on the job shell verifying scope resolution and command dispatch. | Avoids fighting scheduling machinery. |
| **Architecture Tests** | Assemblies, namespaces, type visibility, naming conventions | **NetArchTest** or **ArchUnitNET** executed on every CI build. | Fails the build immediately when layer/module boundaries or conventions drift. |

### 7.2 Integration Testing Mechanics & Gotchas
* **EF Core 9+ `WebApplicationFactory` Replacement Gotcha:** `AddDbContext` registers both `DbContextOptions<T>` and `IDbContextOptionsConfiguration<T>`. You **must remove both** via `services.RemoveAll<...>()` before registering the test container provider, or resolving `DbContext` throws a dual-provider error.
* **Container Lifecycle:** xUnit instantiates a new test class per test method. Move `PostgreSqlContainer` + `WebApplicationFactory<Program>` into a shared **Class or Collection Fixture** and reset tables between tests with **Respawn** so tests run in milliseconds instead of starting a container per test.
* **Test-Double Boundary Rule:** Keep everything you **own** real (routing, filters, validation, handlers, database); replace only what you **do not own** (payment gateways, email APIs, third-party services) with fakes via `builder.ConfigureTestServices(...)`.
* **Test Setup for Always-Valid Models:** Compose public domain factories via small test builders so tests cannot construct impossible states that production code forbids.

### 7.3 Mandatory CI Architecture Test Suite
Compile-time project references prevent circular dependencies, while architecture tests catch illicit project references, unwanted NuGet packages, namespace leaks, and convention drift:

| Rule Category | Enforcement Assertions |
| :--- | :--- |
| **Clean Architecture Dependency Rule** | `Domain` has zero dependencies on `Application`, `Infrastructure`, `Persistence`, `Api`, or `Microsoft.EntityFrameworkCore`. `Application` has zero dependencies on `Infrastructure`, `Persistence`, or `Api`. |
| **Modular Monolith Boundaries** | `ModuleA.*` has zero dependencies on `ModuleB.Domain`, `ModuleB.Application`, or `ModuleB.Infrastructure` (only `ModuleB.Contracts` and `SharedKernel` permitted). |
| **Vertical Slice Isolation** | Slice namespaces under `Features.GroupA` have zero dependencies on `Features.GroupB` internals. |
| **Code & Naming Conventions** | `ICommandHandler` implementations end with `CommandHandler` and are `sealed`; `IQueryHandler` implementations end with `QueryHandler`; repository interfaces live solely in the chosen layer (`Domain` or `Application`); every saga integration event has a registered `IIntegrationEventHandler<T>`. |
| **Known Blind Spots** | Static assembly analysis cannot catch reflection loading types by string name or raw SQL cross-schema joins; mitigate SQL leaks via per-module database users/permissions. |

---

## 8. Anti-Patterns & Red-Flag Audit Checklist

Use this checklist during design reviews, PR audits, and architectural health checks:

| Anti-Pattern / Red Flag | Symptom in Codebase | Corrective Action |
| :--- | :--- | :--- |
| **Leaking Infrastructure into Domain** | `[Table]`, `[Column]`, `[Index]`, `[Required]`, `ILogger`, `DbContext`, or `MediatR` packages inside `Domain`. | Move mappings to `IEntityTypeConfiguration<T>` in Infrastructure; enforce invariants via constructors/factories; raise domain events instead of logging; enforce via CI architecture test. |
| **Anemic Domain Model (in Complex Domain)** | Public getters/setters on entities; mutable `List<T>` properties; 100+ line handlers containing `if` chains of business rules. | Make setters `private`; expose `AsReadOnly()` collections; move rules into entity methods/value objects/domain services; shrink handlers to ≤30–40 lines of orchestration. |
| **Over-Engineering Simple CRUD** | 4–5 projects, CQRS pipeline, domain events, and aggregates built for a 5-endpoint CRUD app, MVP, or internal admin tool. | Collapse to a single project with feature folders / Minimal APIs + direct EF Core or Transaction Scripts. |
| **Mapping Mania** | `Request → RequestDto → Command → Entity → PersistenceModel → ResponseDto → Response` (6 mappers for identical fields) or AutoMapper runtime errors. | Reuse identical request/command types; use EF Core `Select` projections on queries; use explicit manual extension methods for remaining maps; drop AutoMapper. |
| **Ignoring the Read Side** | Query handlers loading full aggregates via repositories (`Include(...)` + change tracking) solely to map them into read DTOs. | Bypass Domain/repositories on queries; project directly to flat DTOs via EF Core `Select` (`AsNoTracking`) or Dapper. |
| **Over-Abstraction** | `IStringHelper`, `IGuidGenerator`, `IOrderMapper`, or 1:1 interfaces for internal pure logic. | Abstract **only** system boundaries: persistence, external APIs, time (`TimeProvider`), file system, caching, messaging, current user. |
| **Monolithic Infrastructure Project** | One `Infrastructure` project importing EF Core, Redis, RabbitMQ, Stripe, SendGrid, AWS, and Azure SDKs together. | Split by concern (`Infrastructure.Persistence`, `Infrastructure.Caching`, `Infrastructure.Messaging`, `Infrastructure.Email`). |
| **Tactical DDD Without Strategic DDD** | Rich aggregates built inside a single shared "God Model" (`Customer`/`Order` with 50+ properties across Sales, Billing, Fulfillment). | Map subdomains & bounded contexts first; give each context its own Ubiquitous Language and focused entity models; integrate via contracts/ACL. |
| **Bloated Shared Kernel / `Common`** | Shared project accumulates business rules, single-module utilities, DTOs, or EF Core/MediatR NuGet packages. | Enforce zero NuGet dependencies; remove any type needed by <2 modules; move infra wiring to shared infrastructure. |
| **Hidden Data Coupling in Modular Monolith** | Cross-schema SQL joins, cross-module foreign keys, shared `DbContext`, or cross-module ACID transactions. | Separate `DbContext` + schema + migrations history table + DB user per module; replace cross-module FKs/transactions with integration events, Outbox, and Sagas. |
| **Distributed Monolith** | Microservices extracted prematurely with unstable boundaries, shared databases, synchronous call chains, and lockstep deployments. | Validate boundaries in a Modular Monolith first; extract only after passing concrete driver + readiness gates. |
| **Dual-Write / Lost Events** | Saving to DB and directly calling broker/event bus without Outbox, or writing Outbox rows in `SavedChangesAsync` (after commit). | Capture domain events in `SavingChangesAsync` interceptor and commit entity + `OutboxMessage` atomically in one transaction; make all consumers idempotent with Inbox. |
| **AuthZ Only in Controllers** | Permission checks confined to ASP.NET Core `[Authorize]` attributes, leaving background jobs, message consumers, and tests unprotected; or `CurrentUserService` silently returning `Guid.Empty` outside HTTP. | Use `[Authorize]` for coarse HTTP auth only; enforce fine-grained permissions in Application pipeline/handlers and ownership in Domain; pass explicit `UserId` or register worker `ICurrentUserService` in jobs. |
| **Misplaced Transaction Boundaries** | `SaveChangesAsync` called inside repository methods, `BeginTransaction` in controllers, transaction-per-HTTP-request middleware, or `TransactionScope` without async flow. | Never call `SaveChanges` in repositories; default to one `IUnitOfWork.SaveChangesAsync` per use case; use `ITransactionManager` only for multi-flush/mixed-writer use cases. |
| **Unsafe Background Services** | Injecting scoped `DbContext`/`ISender` directly into `BackgroundService` constructor, or uncaught exceptions escaping `ExecuteAsync`. | Inject `IServiceScopeFactory` and create a scope per tick (or use Quartz `IJob`); catch non-cancellation exceptions per run so one failure never terminates the host. |
| **In-Memory Concurrency Illusion** | Assuming domain guard checks (`stock >= qty`, `IsEmailUniqueAsync`, balance checks) prevent race conditions across simultaneous requests. | Back domain invariants with DB unique constraints, optimistic concurrency tokens (`xmin`/`rowversion` bumped on child edits too), atomic conditional updates, or saga/reservation workflows. |
| **Unsafe Logging & Caching** | `{@Request}` logging raw passwords/tokens; caching failed `Result` objects; caching without TTLs; business invariants relying on cache presence. | Log request names or mask PII (`[NotLogged]`); guard cache writes on `IsSuccess`; always set TTLs alongside event-driven eviction; pass the Flush Test. |
| **Big-Bang Rewrites** | Halting feature delivery for months to rewrite a legacy monolith from scratch. | Apply Strangler Fig: add feature-flag routing seam, migrate 1 bounded context at a time, sync data, parallel-verify read paths, cut over, and clean up. |