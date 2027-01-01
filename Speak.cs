// Only plain text on stdin is spoken. No shell interpolation or remote voice service.
using System;
using System.Text;
using System.Globalization;
#if PW_TTS
using System.Linq;
using System.Media;
using System.IO;
using Windows.Media.SpeechSynthesis;
using Windows.Storage.Streams;
using Windows.Foundation;
#endif

class Speak {
    [STAThread]
    static int Main(string[] args) {
        try {
            string word;
            using (var input = new System.IO.StreamReader(Console.OpenStandardInput(),new UTF8Encoding(false))) {
                word = (input.ReadLine() ?? "").Trim();
            }
            if (word.Length == 0 || word.Length > 100) return 2;
            bool check=args.Length==1 && args[0]=="--check";
#if PW_TTS
            try {
                var voice=SpeechSynthesizer.AllVoices.Where(v=>v.Language.StartsWith("en-",StringComparison.OrdinalIgnoreCase))
                    .OrderByDescending(v=>v.Language=="en-GB").FirstOrDefault();
                if (voice!=null) {
                    using (var tts=new SpeechSynthesizer()) {
                        tts.Voice=voice;
                        var operation=tts.SynthesizeTextToStreamAsync(word);
                        while (operation.Status==AsyncStatus.Started) System.Threading.Thread.Sleep(15);
                        using (var data=operation.GetResults())
                        using (var reader=new DataReader(data)) {
                            if (data.Size<=44 || data.Size>16000000) return 4;
                            var load=reader.LoadAsync((uint)data.Size);
                            while(load.Status==AsyncStatus.Started) System.Threading.Thread.Sleep(10);
                            var bytes=new byte[load.GetResults()];
                            reader.ReadBytes(bytes);
                            if (bytes.Length<=44) return 4;
                            using (var wav=new MemoryStream(bytes))
                            using (var player=new SoundPlayer(wav)) {
                                if (!check) player.PlaySync();
                            }
                            return 0;
                        }
                    }
                }
            } catch (Exception issue) {
                if (check) Console.Error.WriteLine(issue.GetType().Name+": "+issue.HResult);
            }
#endif
            dynamic synth = Activator.CreateInstance(Type.GetTypeFromProgID("SAPI.SpVoice", true));
            dynamic voices = synth.GetVoices("", "");
            int chosen=-1;
            for (int i=0;i<voices.Count;i++) {
                try {
                    string language=voices.Item(i).GetAttribute("Language");
                    var locale=CultureInfo.GetCultureInfo(Int32.Parse(language.Split(';')[0],NumberStyles.HexNumber));
                    if (locale.TwoLetterISOLanguageName!="en") continue;
                    if (chosen<0 || locale.Name=="en-GB") chosen=i;
                } catch (Exception) { continue; }
            }
            if (chosen<0) return 3;
            synth.Voice=voices.Item(chosen);
            dynamic stream=null;
            if (check) {
                stream=Activator.CreateInstance(Type.GetTypeFromProgID("SAPI.SpMemoryStream", true));
                synth.AudioOutputStream=stream;
            }
            synth.Rate=-1;
            synth.Speak(word,16); // SVSFIsNotXML
            if (stream!=null && stream.GetData().Length==0) return 4;
            return 0;
        } catch (Exception error) {
            if (args.Length==1 && args[0]=="--check") Console.Error.WriteLine(error.ToString());
            return 1;
        }
    }
}
