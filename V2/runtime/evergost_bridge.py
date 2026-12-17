"""Optional bridge: separate an assistant reaction from a forecast of the user's reaction."""
from __future__ import annotations

from .persona import State, route, compose_messages
from evergost.reactions import prepare_reaction, validate_reaction

def prepare_turn(text, state=None, *, final=True, asr_uncertain=False,
                 fact_records=(), history=(), forecast=False, personalized=False,
                 store=None, scope="global", forecast_context=None):
    """Prepare messages only; caller chooses whether and how to invoke a model.

    No profile is read unless the caller explicitly requests personalized forecasting.
    The forecast has its own request and never becomes the assistant's utterance.
    No write to the Store is made by this bridge.
    """
    if type(forecast) is not bool or type(personalized) is not bool:
        raise ValueError("Invalid forecast flags")
    if personalized and (not forecast or store is None):
        raise ValueError("Personalized forecast requires an explicit forecast and Store")
    if forecast_context is not None and not personalized:
        raise ValueError("Personal context requires explicit personalized forecasting")
    decision,next_state=route(text,state or State(),final=final,asr_uncertain=asr_uncertain)
    if decision["suppress_generation"]:
        return {"decision":decision,"assistant_messages":[],"user_forecast_request":None},next_state
    messages=compose_messages(text,decision,fact_records=fact_records,history=history)
    user_forecast_request=None
    if forecast:
        user_forecast_request=prepare_reaction(
            store if personalized else None,
            text,scope=scope,personalized=personalized,
            context=forecast_context if personalized else None,
        )
    return {"decision":decision,"assistant_messages":messages,"user_forecast_request":user_forecast_request},next_state

def validate_user_forecast(request,response,*,model="external"):
    """Schema/provenance validation only; not a behavioral fidelity measurement."""
    return validate_reaction(request,response,model=model)
