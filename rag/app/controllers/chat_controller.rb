class ChatController < ApplicationController
  # POST /chat   요청 본문: { "question": "스터디 언제야?" }
  def create
    render json: RagPipeline.answer(params.require(:question))
  end
end
