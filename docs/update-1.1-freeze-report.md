# Update 1.1 localhost freeze root-cause report

Date: 29 August 2026

## Reproduction

The existing FastAPI and Vite development servers were exercised with Chrome 152 through the DevTools protocol. The initial page loaded normally. Loading supplied cases and starting an investigation then caused React to unmount the application, leaving an empty page that appeared frozen.

Chrome reported:

```text
TypeError: destroy is not a function
at commitHookEffectListUnmount
```

## Root cause

The chat auto-scroll effect used an expression-bodied callback:

```ts
useEffect(() => endRef.current?.scrollIntoView({behavior: 'smooth'}), [conversation]);
```

Chrome 152 returns a `Promise` from smooth `scrollIntoView()`. The effect therefore returned that Promise. React interpreted the returned object as an effect cleanup function and crashed when conversation state changed.

The audit also found two related request-quality problems: a generic API helper converted every `404` into an array regardless of the expected schema, and polling was controlled by a generic busy flag rather than investigation state.

## Fix

- The auto-scroll effect now has a block body and explicitly discards the browser return value.
- Investigation polling has dedicated state, one in-flight request at a time, cleanup, and cancellation.
- Case changes abort stale requests so old results cannot overwrite the newly selected case.
- Identical event, conversation, and evidence responses retain existing React state.
- Uninvestigated cases no longer request the intentionally absent Supervisor result.
- The API helper preserves typed HTTP errors rather than returning a false array shape.

## Verification

After the fix, Chrome completed an investigation and 20 rapid case changes with:

- zero console or runtime errors;
- no infinite request loop;
- one active document;
- a responsive mounted page;
- 5.14 MB JavaScript heap after garbage collection;
- bounded requests corresponding to actual case selections.

The frontend production build also passes.
