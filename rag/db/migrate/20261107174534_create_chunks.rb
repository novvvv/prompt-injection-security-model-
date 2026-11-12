class CreateChunks < ActiveRecord::Migration[8.1]
  def change
    create_table :chunks do |t|
      t.text :content
      t.json :embedding

      t.timestamps
    end
  end
end
