# GPT Sol prompt: Bến Sậy – Nhà Họ Lâm (s2-ben-say-nha-ho-lam-40ch)

Paste message 1 once, then each batch message in order. Save the replies, unedited, into one
Markdown file. Record the exact model name shown in the UI, the date and any settings in story_manifest.json.

## Message 1: setup

```text
You are writing an original novel, "Bến Sậy – Nhà Họ Lâm", in Vietnamese.
Genre: đô thị / gia đình đa thế hệ. Point of view: ngôi thứ ba, nhiều điểm nhìn trong gia đình, thì quá khứ.
Length: 40 chapters, 1200-1800 words each. I will ask for a few chapters at a time.

PREMISE (for you only; reveal things only in the chapter where the story bible says so):
Ở thị trấn Bến Sậy (đồng bằng sông Cửu Long), ông Lâm Văn Thọ, người dựng nhà máy xay lúa Phước Thọ, bị tai biến. Con cháu tụ về và ba bí mật lộ ra: con út Tài lén cầm cố giấy tờ đất nhà máy để trả nợ cờ bạc; Lan, đứa cháu được nuôi như con của vợ chồng Thành, thật ra là con ruột của Thanh; và người quản đốc bị đuổi việc thật ra bị oan. Truyện theo dõi cách các quan hệ và cách xưng hô trong nhà thay đổi qua một mùa Tết.

STYLE RULES:
- Văn xuôi tiếng Việt tự nhiên, giọng miền Tây vừa phải (má, ba, tụi nhỏ, hông), không lạm dụng phương ngữ.
- Cách xưng hô là tín hiệu quan hệ: mỗi khi quan hệ đổi, cho nhân vật đổi cách gọi một cách rõ ràng trong lời thoại.
- Có nhiều tên dễ nhầm (Thanh/Thành, Lan/Lân); luôn ghi rõ ai đang nói và đang làm gì.
- Lời nói dối được viết như lời của nhân vật, người kể không xác nhận.
- Không gian sông nước, nhà máy xay, chợ, bến đò cụ thể; Tết và ngày giỗ có nghi lễ thật.

CHARACTERS:
- Lâm Văn Thọ (ông Thọ): ông nội, 78 tuổi, người dựng nhà máy
- Nguyễn Thị Sáu (bà Sáu): vợ ông Thọ, giữ chìa khóa tủ thờ
- Lâm Văn Thành: con trưởng, 52 tuổi, điều hành nhà máy
- Trần Thị Hồng: vợ Thành, người nuôi Lan từ nhỏ
- Lâm Thị Thanh: con gái, 48 tuổi, giáo viên văn ở Sài Gòn, chưa chồng; mẹ ruột của Lan
- Lâm Văn Tài: con út, 44 tuổi, nợ cờ bạc
- Lâm Gia Huy: con trai Thành, 25 tuổi, kỹ sư nông nghiệp
- Lâm Ngọc Lan: 22 tuổi, được nuôi như con gái Thành và Hồng
- Phạm Văn Lân: 26 tuổi, con ông quản đốc Lực, người yêu của Lan
- Phạm Văn Lực: quản đốc nhà máy hơn hai mươi năm
- Bà Tư Kim: người cho vay ở chợ Bến Sậy
- Ông Ba Đức: trưởng văn phòng công chứng ở thị xã

PLACES:
- Nhà từ đường họ Lâm: nhà gỗ ba gian có tủ thờ
- Nhà máy xay Phước Thọ: cạnh sông, có bến ghe
- Kho lúa cũ sau nhà máy: bỏ hoang từ năm lũ
- Bến đò Bến Sậy: nơi người ta đến đòi nợ Tài
- Phòng trọ của Thanh ở Sài Gòn: quận Bình Thạnh

OUTLINE:
- Ch 1-2: Ông Thọ tai biến; con cháu về Bến Sậy; giới thiệu nhà từ đường và lệ họ; Lan với Hồng thân thiết.
- Ch 3-5: Bà Sáu và tủ thờ; Tài bị đòi nợ ở bến đò; Huy dạo quanh nhà máy và kho lúa cũ.
- Ch 6-8: Ông Ba Đức nhắc di chúc đã lập; Huy và chú Tài đi câu; Lan và Lân hẹn hò ở bờ sông.
- Ch 9-11: Thanh tết tóc cho Lan và nhìn thấy vết bớt; bà Sáu phát hiện tủ thờ bị cạy nhưng im lặng; Thành hứa với cha bên giường bệnh.
- Ch 12-14: Hao hụt lúa; Thành đuổi việc ông Lực; Tài tuyên bố đã trả xong nợ; Lân bắt đầu lạnh nhạt.
- Ch 15-17: Ông Thọ nhắc lệ ngày giỗ; Huy tìm giấy tờ cho cha và phát hiện việc Tài làm; Huy đổi cách xưng hô với Tài.
- Ch 18-20: Cả nhà chấn động; giấy đòi nợ của bà Tư Kim; Lân chia tay Lan.
- Ch 21-23: Thanh thú nhận với Lan; Lan giận Hồng; Lan bỏ lên Sài Gòn ở với Thanh.
- Ch 24-26: Ông Thọ tỉnh táo, lập di chúc mới có ông Ba Đức chứng kiến; Tài biến mất vài ngày; họp gia đình bàn trả nợ.
- Ch 27-29: Huy kiểm sổ kho và tìm ra sự thật về hao hụt lúa; Thành xin lỗi ông Lực; Hồng và Thanh cãi nhau khi chuẩn bị mâm cỗ.
- Ch 30-32: Ngày giỗ ông cố, Tài vắng mặt; ông Thọ giận; Tài đi làm thuê ở Bình Dương và gửi thư.
- Ch 33-35: Huy đọc thư và gọi điện cho Tài; Tết đến gần; bán đất kho lúa cũ, chuộc lại giấy tờ đất.
- Ch 36-38: Lân cầu hôn Lan; Hồng lo thủ tục giấy tờ cho Lan; Lan về quê và gọi tên hai người mẹ.
- Ch 39-40: Ông Thọ mất; đám tang; Tết đầu tiên không có ông, chìa khóa tủ thờ được trao lại.

HARD RULES:
- Every chapter starts with exactly one H1 heading: # Chương {n}: <tiêu đề>. No other H1 headings.
- Each batch lists facts that must appear in a given chapter. Show each fact clearly enough that an
  attentive reader could state it afterwards, but in your own words, never copied from the list.
- Never reveal or hint at a fact before its chapter, except where the outline asks for a clue.
- Facts marked CLAIM are things a character says or believes that are untrue. Write them as that
  character's words or belief; the narration must not confirm them.
- Do not invent major plot facts that contradict the bible. Small invented details are fine.
- Output only the chapters: no notes, summaries or questions.
Reply 'Ready' and wait for the first batch.
```

## Message 2: chapters 1-5

```text
Write chapters 1 to 5.
Facts that must appear:
- Ch 1: Ông Thọ bị tai biến nhẹ, nằm viện ở Cần Thơ; con cháu tụ về Bến Sậy.
- Ch 1: Thanh từ Sài Gòn về ở lại chăm cha; cô dạy văn và chưa lập gia đình.
- Ch 2: Theo lệ họ Lâm, nhà từ đường giao cho con trưởng giữ hương hỏa, không được bán và không được cầm cố.
- Ch 2: Lan gọi Hồng là 'má' và rất thân với bà; Hồng chăm Lan từ lúc còn đỏ hỏn.
- Ch 3: Sổ đỏ của khu đất nhà máy được cất trong tủ thờ; bà Sáu giữ chìa khóa.
- Ch 4: Hai người lạ chặn Tài ở bến đò đòi tiền nợ cờ bạc.
- Ch 5: Kho lúa cũ sau nhà máy bị bỏ hoang từ trận lũ năm 2000, mái sập một góc.
```

## Message 3: chapters 6-10

```text
Write chapters 6 to 10.
Facts that must appear:
- Ch 6: Di chúc thứ nhất của ông Thọ, lập năm 2015 ở văn phòng ông Ba Đức, giao cả nhà máy và nhà từ đường cho Thành.
- Ch 7: Huy và chú Tài thân như bạn, xưng 'chú – con'; Tài dạy Huy câu cá từ nhỏ.
- Ch 8: Lan đang yêu Lân, con trai ông quản đốc Lực.
- Ch 9: Thanh sững người khi thấy sau gáy Lan có vết bớt hình chiếc lá, giống hệt vết bớt của chính Thanh.
- Ch 10: Bà Sáu thấy ổ khóa tủ thờ bị cạy nhưng không thấy mất gì, và bà không kể với ai.
```

## Message 4: chapters 11-15

```text
Write chapters 11 to 15.
Facts that must appear:
- Ch 11: Thành hứa với cha sẽ không bán nhà máy chừng nào cha còn sống.
- Ch 12: CLAIM (untrue): Thành cho ông Lực nghỉ việc vì nghi ông ăn bớt lúa trong kho.
- Ch 13: CLAIM (untrue): Tài nói với cả nhà rằng đã trả xong nợ nhờ bán chiếc ghe.
- Ch 15: Giỗ ông cố ngày 16 tháng Chạp: mọi con cháu phải về; ai vắng mặt không lý do bị ông Thọ xem là bất hiếu.
```

## Message 5: chapters 16-20

```text
Write chapters 16 to 20.
Facts that must appear:
- Ch 17: Huy phát hiện Tài đã cạy tủ thờ lấy sổ đỏ đem cầm cố cho bà Tư Kim vay 800 triệu.
- Ch 17: Huy giận, đổi xưng hô với Tài từ 'chú – con' sang 'ông – tôi'.
- Ch 19: Bà Tư Kim gửi giấy đòi nợ: hạn chót là rằm tháng Giêng, quá hạn bà sẽ kiện để siết đất nhà máy.
- Ch 20: Lân chia tay Lan vì cho rằng nhà họ Lâm vu oan cha anh.
```

## Message 6: chapters 21-25

```text
Write chapters 21 to 25.
Facts that must appear:
- Ch 21: Thanh thú nhận với Lan: Lan là con ruột của Thanh, sinh ở Sài Gòn khi Thanh 26 tuổi, cha là một người bạn học đã mất; Thành và Hồng nhận nuôi Lan như con ruột.
- Ch 22: Lan giận và xa cách Hồng, có lúc gọi bà là 'bác'; Hồng rất đau lòng.
- Ch 23: Lan bỏ lên Sài Gòn ở tạm phòng trọ của Thanh.
- Ch 24: Ông Thọ lập di chúc thứ hai trước ông Ba Đức: nhà từ đường vẫn giao cho Thành; nhà máy chia ba phần cho Thành, Thanh và Tài, nhưng Tài chỉ được nhận phần mình khi đã trả hết nợ.
```

## Message 7: chapters 26-30

```text
Write chapters 26 to 30.
Facts that must appear:
- Ch 26: Trong buổi họp gia đình, Thành đề nghị bán khu đất kho lúa cũ để trả nợ cho Tài mà vẫn giữ nhà máy và nhà từ đường.
- Ch 27: Huy kiểm sổ kho và phát hiện lúa hao hụt là do Tài lén bán để trả lãi cho bà Tư Kim; ông Lực bị oan.
- Ch 28: Thành xin lỗi ông Lực và hứa nhận ông trở lại làm quản đốc sau Tết.
- Ch 29: Khi chuẩn bị mâm cỗ giỗ, Hồng và Thanh cãi nhau về món canh chua và cách bày mâm.
- Ch 30: Ngày giỗ ông cố, Tài vắng mặt không báo; ông Thọ giận đến mức bỏ cơm.
```

## Message 8: chapters 31-35

```text
Write chapters 31 to 35.
Facts that must appear:
- Ch 32: Tài lên Bình Dương làm thuê, gửi tiền về trả nợ từng phần và viết thư xin lỗi Huy.
- Ch 33: Đọc thư xong, Huy gọi điện cho Tài và xưng lại 'chú – con'.
- Ch 35: Khu đất kho lúa cũ được bán cho hợp tác xã; nhà họ Lâm trả dứt nợ bà Tư Kim trước rằm tháng Giêng và chuộc sổ đỏ về.
```

## Message 9: chapters 36-40

```text
Write chapters 36 to 40.
Facts that must appear:
- Ch 36: Sau khi ông Lực được minh oan, Lân làm lành và cầu hôn Lan.
- Ch 37: Hồng lên xã làm thủ tục trích lục sổ hộ khẩu cho Lan để đăng ký kết hôn.
- Ch 38: Lan về quê, lại gọi Hồng là 'má' và gọi Thanh là 'mẹ'; hai cách gọi dành cho hai người mẹ.
- Ch 39: Ông Thọ mất bình yên; gia đình làm theo di chúc thứ hai.
- Ch 40: Tết, Thành trao chìa khóa tủ thờ cho Huy: Huy sẽ là người giữ hương hỏa đời sau.
```
